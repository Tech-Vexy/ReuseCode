"""Connector HTTP plumbing: retries, rate-limit handling and error clarity.

These use ``httpx.MockTransport`` so no network is touched and the retry logic is
exercised deterministically (backoff is zeroed out via ``backoff_base=0``).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest

from reusecode.config import Settings
from reusecode.connectors.github import ConnectorError, SpritesGitHubConnector


def _settings(**overrides: object) -> Settings:
    base: dict[str, object] = {"backoff_base": 0.0, "max_retries": 2, "request_timeout": 1.0}
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def _connector(handler, **overrides: object) -> tuple[SpritesGitHubConnector, httpx.AsyncClient]:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    settings = _settings(github_gateway_url="https://gateway.test", **overrides)
    return SpritesGitHubConnector(settings, client=client), client


async def test_retries_transient_5xx_then_succeeds():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503, json={"message": "unavailable"})
        return httpx.Response(200, json={"full_name": "octocat/Hello-World"})

    connector, client = _connector(handler)
    repo = await connector.get_repository("octocat/Hello-World")
    assert repo["full_name"] == "octocat/Hello-World"
    assert calls["n"] == 2  # the 503 was retried exactly once
    await client.aclose()


async def test_client_error_fails_fast_without_retry():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(404, json={"message": "Not Found"})

    connector, client = _connector(handler)
    with pytest.raises(ConnectorError) as excinfo:
        await connector.get_repository("nope/nope")
    message = str(excinfo.value)
    assert "404" in message and "not found" in message
    assert calls["n"] == 1  # a 404 is not retried
    await client.aclose()


async def test_rate_limit_403_is_retried():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(
                403,
                headers={"X-RateLimit-Remaining": "0"},
                json={"message": "API rate limit exceeded"},
            )
        return httpx.Response(200, json={"full_name": "octocat/Hello-World"})

    connector, client = _connector(handler)
    repo = await connector.get_repository("octocat/Hello-World")
    assert repo["full_name"] == "octocat/Hello-World"
    assert calls["n"] == 2
    await client.aclose()


async def test_plain_403_is_not_retried_and_explains_itself():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(
            403, json={"message": "Resource not accessible by integration"}
        )

    connector, client = _connector(handler)
    with pytest.raises(ConnectorError) as excinfo:
        await connector.get_repository("private/repo")
    assert "access denied" in str(excinfo.value)
    assert calls["n"] == 1
    await client.aclose()


async def test_verify_reports_rate_limit_headers():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"X-RateLimit-Limit": "60", "X-RateLimit-Remaining": "59"},
            json={"full_name": "octocat/Hello-World", "default_branch": "master"},
        )

    connector, client = _connector(handler)
    status = await connector.verify()
    assert status.reachable is True
    assert status.rate_limit.get("limit") == "60"
    assert status.rate_limit.get("remaining") == "59"
    await client.aclose()


def _no_gateway_client() -> httpx.AsyncClient:
    """A client whose gateway-list discovery finds no granted connectors."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"connections": []})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_base_prefers_gateway_then_falls_back_to_direct_token():
    # An explicit gateway URL wins and never touches the network.
    gateway = SpritesGitHubConnector(_settings(github_gateway_url="https://gateway.test/"))
    assert await gateway._base() == "https://gateway.test"

    # No gateway URL and discovery finds nothing: fall back to the direct token.
    client = _no_gateway_client()
    direct = SpritesGitHubConnector(
        _settings(github_gateway_url="", github_token="ghp_test", github_api_base="https://api.github.com"),
        client=client,
    )
    assert await direct._base() == "https://api.github.com"
    await client.aclose()


async def test_base_raises_a_helpful_error_without_credentials():
    client = _no_gateway_client()
    connector = SpritesGitHubConnector(_settings(github_gateway_url="", github_token=None), client=client)
    with pytest.raises(ConnectorError) as excinfo:
        await connector._base()
    message = str(excinfo.value)
    assert "REUSECODE_GITHUB_GATEWAY_URL" in message
    assert "REUSECODE_GITHUB_TOKEN" in message
    await client.aclose()


def test_retry_delay_honours_retry_after_header():
    connector = SpritesGitHubConnector(_settings(backoff_base=1.0))
    response = httpx.Response(429, headers={"Retry-After": "3"})
    assert connector._retry_delay(response, attempt=0) == 3.0


def test_retry_delay_caps_retry_after_header():
    connector = SpritesGitHubConnector(_settings(backoff_base=1.0))
    response = httpx.Response(429, headers={"Retry-After": "3600"})
    assert connector._retry_delay(response, attempt=0) == 60.0


def test_retry_delay_accepts_http_date_retry_after():
    connector = SpritesGitHubConnector(_settings(backoff_base=1.0))
    retry_at = datetime.now(UTC) + timedelta(days=1)
    response = httpx.Response(429, headers={"Retry-After": format_datetime(retry_at, usegmt=True)})
    assert connector._retry_delay(response, attempt=0) == 60.0
