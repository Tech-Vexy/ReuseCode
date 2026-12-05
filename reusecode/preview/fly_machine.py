"""Fly Machines REST API client for temporary web-preview Machines.

The Fly Machines API (``https://api.machines.dev/v1``) creates and destroys
individual Fly Machines within a Fly app.  Unlike Fly Sprites, Machines are
plain Docker containers; we use them here as ephemeral preview environments
that the agent can hand the user a live URL for and then delete.

Authentication
--------------
Two interchangeable credential paths, resolved lazily on first request:

1. **Explicit gateway URL** (``REUSECODE_FLY_GATEWAY_URL``) or **API token**
   (``FLY_API_TOKEN`` / ``REUSECODE_FLY_API_TOKEN``) when configured.
2. **Fly.io connector auto-discovery** via ``GET /v1/gateway/list`` — only
   works inside a Sprite, where the gateway authenticates by Fly request
   signature and no token is needed at all.

The gateway proxies the Machines API root; ReuseCode appends ``/v1`` when the
gateway URL does not already end with it.

Fly app prerequisite
--------------------
The Fly app referenced by ``fly_app_name`` must already exist::

    fly apps create --name reusecode-preview --org personal

The Machine API does not create apps; it only creates Machines within them.

Preview URL construction
------------------------
Fly exposes every Machine at ``https://<machine-id>.<app-name>.fly.dev``
when the app has a shared IP address.  For this to work:

* The Machine must listen on port 8080 (the default Fly proxy port).
* The app must have an allocated shared IPv4/IPv6 (run once:
  ``fly ips allocate-v4 --shared -a <app-name>``).

The URL is returned immediately after the Machine reaches ``started`` state;
it may take a few seconds for the TLS certificate to become active.
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
from pydantic import BaseModel

from ..connectors.gateway import discover_fly_gateway

__all__ = ["FlyMachinesClient", "PreviewInfo", "PreviewError"]

_MACHINES_API = "https://api.machines.dev/v1"

# Default Machine config: 1 shared vCPU, 256 MB RAM, auto-stop after 5 min idle.
_DEFAULT_GUEST = {"cpu_kind": "shared", "cpus": 1, "memory_mb": 256}

# How long (seconds) to wait for a Machine to reach `started`.
_START_TIMEOUT = 90
_POLL_INTERVAL = 2


class PreviewError(RuntimeError):
    """Raised when a preview Machine operation fails."""


class PreviewInfo(BaseModel):
    """Details of a running preview Machine."""

    machine_id: str
    app_name: str
    region: str
    image: str
    url: str
    private_ip: str = ""
    state: str = "started"


def _normalize_machines_base(url: str) -> str:
    """Return a Machines-API base URL, appending ``/v1`` when missing.

    Connector gateways proxy the provider's API root (``api.machines.dev``),
    while the REST paths used here live under ``/v1``. An explicit
    ``api_base`` that already contains ``/v1`` is left untouched.
    """
    base = url.rstrip("/")
    return base if base.endswith("/v1") else f"{base}/v1"


class FlyMachinesClient:
    """Thin async client for the Fly Machines REST API.

    All methods are coroutines.  Instantiate once per agent session and close
    with :meth:`aclose` or use as an async context manager.

    Parameters
    ----------
    api_token:
        Fly.io API token.  Read from ``FLY_API_TOKEN`` /
        ``REUSECODE_FLY_API_TOKEN`` when not supplied directly. May be
        ``None`` when the Fly.io Sprites connector gateway is used instead —
        the gateway authenticates by request signature and holds the
        credential itself.
    app_name:
        Fly app that owns the preview Machines.
    region:
        Fly region for new Machines (e.g. ``"iad"``).
    image:
        Docker image the preview Machine runs.
    api_base:
        Override the Machines API base URL (useful for testing).
    gateway_url:
        Explicit Sprites Fly-connector gateway URL
        (``REUSECODE_FLY_GATEWAY_URL``). Takes precedence over token auth.
    discover_gateway:
        When no token or explicit gateway is configured, attempt connector
        auto-discovery via ``/v1/gateway/list`` (inside a Sprite only).
    """

    def __init__(
        self,
        api_token: str | None,
        *,
        app_name: str = "reusecode-preview",
        region: str = "iad",
        image: str = "ghcr.io/superfly/flyio-preview:latest",
        api_base: str = _MACHINES_API,
        gateway_url: str | None = None,
        discover_gateway: bool = True,
    ) -> None:
        self._token = (api_token or "").strip() or None
        self.app_name = app_name
        self.region = region
        self.image = image
        self._base = api_base.rstrip("/")
        self._gateway_url = (gateway_url or "").strip().rstrip("/") or None
        self._discover_gateway = discover_gateway
        self._gateway_cache: str | None = None
        self._gateway_resolved = False
        self._client: httpx.AsyncClient | None = None

    # ------------------------------------------------------------------
    # Async context manager
    # ------------------------------------------------------------------

    async def __aenter__(self) -> FlyMachinesClient:
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    # ------------------------------------------------------------------
    # HTTP plumbing
    # ------------------------------------------------------------------

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    async def _api_prefix(self) -> str:
        """Resolve the Machines API base URL for requests.

        Order: explicit ``gateway_url`` → API token (direct
        ``api.machines.dev``) → Sprites Fly-connector auto-discovery → error.
        Discovery is attempted at most once per client.
        """
        if self._gateway_url:
            return _normalize_machines_base(self._gateway_url)
        if self._token:
            return self._base
        if self._discover_gateway and not self._gateway_resolved:
            self._gateway_resolved = True
            self._gateway_cache = await discover_fly_gateway()
        if self._gateway_cache:
            return _normalize_machines_base(self._gateway_cache)
        raise PreviewError(
            "No Fly.io credentials found. Either run inside a Sprite with the "
            "Fly.io connector granted (auto-discovered via /v1/gateway/list), "
            "set REUSECODE_FLY_GATEWAY_URL to the connector's gateway URL, or "
            "set FLY_API_TOKEN / REUSECODE_FLY_API_TOKEN for local development."
        )

    async def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self._base,
                headers=self._headers(),
                timeout=30.0,
                follow_redirects=True,
            )
        return self._client

    async def _request(
        self,
        method: str,
        path: str,
        **kwargs: Any,
    ) -> httpx.Response:
        client = await self._http()
        url = f"{await self._api_prefix()}{path}"
        try:
            resp = await client.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            raise PreviewError(f"Fly Machines API request failed: {exc}") from exc
        if resp.status_code == 404:
            return resp
        if resp.status_code >= 400:
            raise PreviewError(
                f"Fly Machines API HTTP {resp.status_code} for {method} {path}: "
                f"{resp.text[:300]}"
            )
        return resp

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def create_preview(
        self,
        *,
        env: dict[str, str] | None = None,
        port: int = 8080,
        image: str | None = None,
        region: str | None = None,
        machine_name: str | None = None,
        auto_destroy: bool = True,
    ) -> PreviewInfo:
        """Create a preview Machine and wait for it to start.

        Parameters
        ----------
        env:
            Environment variables injected into the container.
        port:
            Port the container listens on (exposed via Fly's HTTP proxy).
            Defaults to 8080.
        image:
            Override the image for this preview (falls back to
            ``self.image``).
        region:
            Override the region (falls back to ``self.region``).
        machine_name:
            Optional human-readable name; auto-generated when absent.
        auto_destroy:
            When ``True`` (default) the Machine is configured to self-destroy
            after stopping, so leaked Machines don't accumulate if the agent
            crashes before calling :meth:`destroy_preview`.

        Returns
        -------
        PreviewInfo
            Contains ``machine_id`` and ``url`` for the user's browser.
        """
        chosen_image = image or self.image
        chosen_region = region or self.region

        services: list[dict[str, Any]] = [
            {
                "protocol": "tcp",
                "internal_port": port,
                "ports": [
                    {"port": 443, "handlers": ["tls", "http"]},
                    {"port": 80, "handlers": ["http"]},
                ],
                "concurrency": {"type": "connections", "hard_limit": 25, "soft_limit": 20},
            }
        ]

        body: dict[str, Any] = {
            "config": {
                "image": chosen_image,
                "guest": _DEFAULT_GUEST,
                "env": env or {},
                "services": services,
                "auto_destroy": auto_destroy,
                "restart": {"policy": "no"},
            },
            "region": chosen_region,
            "skip_launch": False,
        }
        if machine_name:
            body["name"] = machine_name

        resp = await self._request(
            "POST",
            f"/apps/{self.app_name}/machines",
            json=body,
        )
        data = resp.json()
        machine_id: str = data["id"]
        private_ip: str = data.get("private_ip", "")

        # Wait for the Machine to reach `started`.
        await self._wait_started(machine_id)

        url = self._preview_url(machine_id)
        return PreviewInfo(
            machine_id=machine_id,
            app_name=self.app_name,
            region=chosen_region,
            image=chosen_image,
            url=url,
            private_ip=private_ip,
            state="started",
        )

    async def get_url(self, machine_id: str) -> str:
        """Return the public preview URL for a running Machine."""
        return self._preview_url(machine_id)

    async def destroy_preview(self, machine_id: str, *, force: bool = True) -> None:
        """Stop and permanently delete a preview Machine.

        Sets ``force=True`` by default so the Machine is killed immediately
        rather than waiting for in-flight requests to drain.

        Raises :class:`PreviewError` only on unexpected API errors; a 404
        (Machine already gone) is silently swallowed so callers can call
        ``destroy_preview`` idempotently.
        """
        # Stop first (best-effort — Machine may already be stopped).
        try:
            await self._request(
                "POST",
                f"/apps/{self.app_name}/machines/{machine_id}/stop",
                json={"signal": "SIGKILL" if force else "SIGTERM"},
            )
        except PreviewError:
            pass  # already stopped or not found

        # Delete.
        resp = await self._request(
            "DELETE",
            f"/apps/{self.app_name}/machines/{machine_id}",
            params={"force": "true" if force else "false"},
        )
        if resp.status_code == 404:
            return  # already gone — treat as success

    async def list_previews(self) -> list[PreviewInfo]:
        """Return all Machines currently running in the preview app."""
        resp = await self._request("GET", f"/apps/{self.app_name}/machines")
        machines: list[dict[str, Any]] = resp.json() if resp.status_code != 404 else []
        results: list[PreviewInfo] = []
        for m in machines:
            mid = m.get("id", "")
            state = m.get("state", "")
            cfg = m.get("config", {})
            results.append(
                PreviewInfo(
                    machine_id=mid,
                    app_name=self.app_name,
                    region=m.get("region", ""),
                    image=cfg.get("image", ""),
                    url=self._preview_url(mid),
                    private_ip=m.get("private_ip", ""),
                    state=state,
                )
            )
        return results

    async def get_machine(self, machine_id: str) -> dict[str, Any] | None:
        """Return raw Machine metadata, or ``None`` if not found."""
        resp = await self._request(
            "GET", f"/apps/{self.app_name}/machines/{machine_id}"
        )
        if resp.status_code == 404:
            return None
        return resp.json()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _preview_url(self, machine_id: str) -> str:
        """Construct the public HTTPS URL for a Machine.

        Fly exposes every Machine at:
        ``https://<machine-id>.<app-name>.fly.dev``
        """
        return f"https://{machine_id}.{self.app_name}.fly.dev"

    async def _wait_started(
        self,
        machine_id: str,
        timeout: float = _START_TIMEOUT,
    ) -> None:
        """Poll until the Machine reaches ``started`` or ``timeout`` elapses."""
        deadline = asyncio.get_event_loop().time() + timeout
        while asyncio.get_event_loop().time() < deadline:
            data = await self.get_machine(machine_id)
            if data is None:
                raise PreviewError(f"Machine {machine_id!r} disappeared while waiting to start")
            state = data.get("state", "")
            if state == "started":
                return
            if state in {"failed", "destroyed", "destroying"}:
                raise PreviewError(
                    f"Machine {machine_id!r} entered terminal state {state!r} before starting"
                )
            await asyncio.sleep(_POLL_INTERVAL)
        raise PreviewError(
            f"Machine {machine_id!r} did not reach 'started' within {timeout}s"
        )


def build_fly_client(settings: Any) -> FlyMachinesClient | None:
    """Build a :class:`FlyMachinesClient` from :class:`~reusecode.config.Settings`.

    Returns ``None`` only in offline mode. Credentials are resolved lazily on
    first request: ``REUSECODE_FLY_GATEWAY_URL`` → ``FLY_API_TOKEN`` /
    ``REUSECODE_FLY_API_TOKEN`` → Sprites Fly-connector auto-discovery.
    """
    if getattr(settings, "offline", False):
        return None
    return FlyMachinesClient(
        api_token=getattr(settings, "fly_api_token", None),
        gateway_url=getattr(settings, "fly_gateway_url", "") or None,
        app_name=getattr(settings, "fly_app_name", "reusecode-preview"),
        region=getattr(settings, "fly_preview_region", "iad"),
        image=getattr(settings, "fly_preview_image", "ghcr.io/superfly/flyio-preview:latest"),
        api_base=getattr(settings, "fly_machines_api_base", "") or _MACHINES_API,
    )
