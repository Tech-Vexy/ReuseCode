"""Generic Sprites connector-gateway discovery.

Inside a Fly.io Sprite, ``GET https://api.sprites.dev/v1/gateway/list`` returns
the connectors granted to the org — authenticated by the Sprite's request
signature, no token required. Each granted connection exposes a
``gateway_base_url`` that proxies the provider's API.
"""

from __future__ import annotations

from typing import Any

import httpx

GATEWAY_LIST_URL = "https://api.sprites.dev/v1/gateway/list"


def _extract_connector_gateway(payload: Any, provider: str) -> str | None:
    """Pull a provider's ``gateway_base_url`` out of a ``gateway/list`` payload.

    Known shape::

        {"available": [...provider catalog...],
         "connections": [{"provider": "github",
                          "gateway_base_url": "https://api.sprites.dev/v1/gateway/github/<id>",
                          ...}]}

    Falls back to a tolerant walk so schema drift doesn't break discovery.
    """
    provider = provider.lower()

    def from_connections(node: Any) -> str | None:
        if isinstance(node, dict):
            conns = node.get("connections")
            if isinstance(conns, list):
                for conn in conns:
                    if not isinstance(conn, dict):
                        continue
                    if str(conn.get("provider", "")).lower() != provider:
                        continue
                    url = conn.get("gateway_base_url") or conn.get("base_url") or conn.get("gateway_url")
                    if isinstance(url, str) and url.startswith("http"):
                        return url.rstrip("/")
            for value in node.values():
                found = from_connections(value)
                if found:
                    return found
        elif isinstance(node, list):
            for item in node:
                found = from_connections(item)
                if found:
                    return found
        return None

    found = from_connections(payload)
    if found:
        return found

    # Tolerant fallback: find any subtree that looks like the provider and
    # contains a gateway-looking URL.
    def deep_url(node: Any) -> str | None:
        if isinstance(node, dict):
            for key in ("gateway_base_url", "base_url", "gateway_url", "url"):
                value = node.get(key)
                if isinstance(value, str) and value.startswith("http"):
                    if key == "url" and "gateway" not in value:
                        continue
                    return value.rstrip("/")
            for value in node.values():
                hit = deep_url(value)
                if hit:
                    return hit
        elif isinstance(node, list):
            for item in node:
                hit = deep_url(item)
                if hit:
                    return hit
        elif isinstance(node, str) and node.startswith("http") and "gateway" in node:
            return node.rstrip("/")
        return None

    def walk(node: Any) -> str | None:
        if isinstance(node, dict):
            text = " ".join(
                [str(node.get(k, "")) for k in ("provider", "name", "type", "id")] + [str(k) for k in node.keys()]
            ).lower()
            if provider in text:
                hit = deep_url(node)
                if hit:
                    return hit
            for value in node.values():
                hit = walk(value)
                if hit:
                    return hit
        elif isinstance(node, list):
            for item in node:
                hit = walk(item)
                if hit:
                    return hit
        return None

    return walk(payload)


async def discover_connector_gateway(
    provider: str,
    client: httpx.AsyncClient | None = None,
) -> str | None:
    """Discover a connector's gateway base URL from inside a Sprite.

    ``provider`` is the connector provider name (``"github"``, ``"pinecone"``,
    ``"openrouter"`` ...). Returns ``None`` when not running inside a Sprite or
    when the connector is not granted to this Sprite's access policy.
    """
    owns = client is None
    http = client or httpx.AsyncClient(timeout=15.0)
    try:
        # Override Accept: callers may share a client with provider-specific
        # Accept headers (e.g. GitHub's vendored media type), which the gateway
        # list endpoint rejects with 406.
        resp = await http.get(GATEWAY_LIST_URL, headers={"Accept": "application/json"})
        if resp.status_code != 200:
            return None
        return _extract_connector_gateway(resp.json(), provider)
    except (httpx.HTTPError, ValueError):
        return None
    finally:
        if owns:
            await http.aclose()


async def discover_gemini_gateway(client: httpx.AsyncClient | None = None) -> str | None:
    """Discover the Gemini connector's gateway URL from inside a Sprite.

    Returns ``None`` when not running inside a Sprite or when the Gemini
    connector (AI Inference → Gemini) is not granted to this Sprite.
    """
    return await discover_connector_gateway("gemini", client=client)


async def discover_bitbucket_gateway(client: httpx.AsyncClient | None = None) -> str | None:
    """Discover the Bitbucket connector's gateway URL from inside a Sprite.

    Returns ``None`` when not running inside a Sprite or when the Bitbucket
    connector is not granted to this Sprite's access policy — in which case
    callers should fall back to ``REUSECODE_BITBUCKET_GATEWAY_URL`` or
    ``REUSECODE_BITBUCKET_TOKEN``.
    """
    return await discover_connector_gateway("bitbucket", client=client)


async def discover_tavily_gateway(client: httpx.AsyncClient | None = None) -> str | None:
    """Discover the Tavily connector's gateway URL from inside a Sprite.

    Returns ``None`` when not running inside a Sprite or when the Tavily
    connector is not granted to this Sprite's access policy.
    """
    return await discover_connector_gateway("tavily", client=client)


# Provider slugs the Sprites connector catalog may use for Fly.io.
_FLY_PROVIDER_NAMES = ("fly", "flyio", "fly_io")


async def discover_fly_gateway(client: httpx.AsyncClient | None = None) -> str | None:
    """Discover the Fly.io connector's gateway URL from inside a Sprite.

    Tries the known provider slugs in order and returns the first granted
    gateway. Returns ``None`` when not running inside a Sprite or when no
    Fly.io connector is granted to this Sprite's access policy.
    """
    owns = client is None
    http = client or httpx.AsyncClient(timeout=15.0)
    try:
        # One list call, then match each candidate provider slug locally.
        resp = await http.get(GATEWAY_LIST_URL, headers={"Accept": "application/json"})
        if resp.status_code != 200:
            return None
        payload = resp.json()
        for name in _FLY_PROVIDER_NAMES:
            found = _extract_connector_gateway(payload, name)
            if found:
                return found
        return None
    except (httpx.HTTPError, ValueError):
        return None
    finally:
        if owns:
            await http.aclose()
