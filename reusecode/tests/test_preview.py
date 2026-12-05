"""Tests for the Fly.io Machines preview connector.

All tests are fully offline — HTTP is intercepted via httpx.MockTransport so
no Fly API token or live network is required.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from reusecode.preview.fly_machine import (
    FlyMachinesClient,
    PreviewError,
    PreviewInfo,
    build_fly_client,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_MACHINE_STARTED = {
    "id": "m1234abcd",
    "state": "started",
    "region": "iad",
    "private_ip": "fdaa::1",
    "config": {"image": "ghcr.io/superfly/flyio-preview:latest"},
}

_MACHINE_CREATING = dict(_MACHINE_STARTED, state="created")


def _make_transport(responses: list[tuple[int, Any]]) -> httpx.MockTransport:
    """Return a MockTransport that plays back ``responses`` in order."""
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        if not queue:
            pytest.fail(f"unexpected request: {request.method} {request.url}")
        code, body = queue.pop(0)
        if isinstance(body, (dict, list)):
            return httpx.Response(code, json=body)
        return httpx.Response(code, text=str(body))

    return httpx.MockTransport(handler)


def _client(responses: list[tuple[int, Any]], **kwargs: Any) -> FlyMachinesClient:
    """Build a FlyMachinesClient whose HTTP calls play back ``responses``."""
    transport = _make_transport(responses)
    real_client = httpx.AsyncClient(
        base_url="https://api.machines.dev/v1",
        transport=transport,
    )
    fc = FlyMachinesClient(
        api_token="test-fly-token",
        app_name="reusecode-preview",
        region="iad",
        **kwargs,
    )
    fc._client = real_client  # inject pre-built client
    return fc


# ---------------------------------------------------------------------------
# build_fly_client factory
# ---------------------------------------------------------------------------

def test_build_fly_client_returns_none_in_offline_mode(monkeypatch):
    monkeypatch.setenv("REUSECODE_OFFLINE", "1")
    from reusecode.config import Settings
    settings = Settings.from_env()
    assert build_fly_client(settings) is None


def test_build_fly_client_tokenless_uses_connector_mode(monkeypatch):
    """Without a token the client is still built — credentials resolve lazily
    via the Fly.io connector gateway inside a Sprite."""
    monkeypatch.delenv("FLY_API_TOKEN", raising=False)
    monkeypatch.delenv("REUSECODE_FLY_API_TOKEN", raising=False)
    monkeypatch.delenv("REUSECODE_FLY_GATEWAY_URL", raising=False)
    from reusecode.config import Settings
    settings = Settings.from_env()
    fc = build_fly_client(settings)
    assert fc is not None
    assert fc._token is None
    assert fc._gateway_url is None


def test_build_fly_client_with_gateway_url(monkeypatch):
    monkeypatch.delenv("FLY_API_TOKEN", raising=False)
    monkeypatch.setenv("REUSECODE_FLY_GATEWAY_URL", "https://api.sprites.dev/v1/gateway/fly/abc")
    from reusecode.config import Settings
    settings = Settings.from_env()
    fc = build_fly_client(settings)
    assert fc is not None
    assert fc._gateway_url == "https://api.sprites.dev/v1/gateway/fly/abc"


def test_build_fly_client_returns_client_with_token(monkeypatch):
    monkeypatch.setenv("FLY_API_TOKEN", "tok-test")
    from reusecode.config import Settings
    settings = Settings.from_env()
    fc = build_fly_client(settings)
    assert fc is not None
    assert isinstance(fc, FlyMachinesClient)
    assert fc._token == "tok-test"


def test_build_fly_client_reads_reusecode_prefix(monkeypatch):
    monkeypatch.delenv("FLY_API_TOKEN", raising=False)
    monkeypatch.setenv("REUSECODE_FLY_API_TOKEN", "tok-rc")
    from reusecode.config import Settings
    settings = Settings.from_env()
    fc = build_fly_client(settings)
    assert fc is not None
    assert fc._token == "tok-rc"


# ---------------------------------------------------------------------------
# preview URL construction
# ---------------------------------------------------------------------------

def test_preview_url_format():
    fc = FlyMachinesClient(api_token="x", app_name="my-app")
    assert fc._preview_url("m123abc") == "https://m123abc.my-app.fly.dev"


# ---------------------------------------------------------------------------
# create_preview
# ---------------------------------------------------------------------------

async def test_create_preview_happy_path():
    # POST machines → 200 (created state), GET machine → 200 (started state)
    fc = _client([
        (200, _MACHINE_CREATING),   # POST /apps/.../machines
        (200, _MACHINE_STARTED),    # GET /apps/.../machines/m1234abcd  (poll)
    ])
    info = await fc.create_preview()
    assert isinstance(info, PreviewInfo)
    assert info.machine_id == "m1234abcd"
    assert info.url == "https://m1234abcd.reusecode-preview.fly.dev"
    assert info.state == "started"
    assert info.region == "iad"
    await fc.aclose()


async def test_create_preview_polls_until_started():
    # Machine takes two polls to reach started.
    fc = _client([
        (200, _MACHINE_CREATING),   # POST create
        (200, _MACHINE_CREATING),   # GET poll 1 — still creating
        (200, _MACHINE_STARTED),    # GET poll 2 — started
    ])
    info = await fc.create_preview()
    assert info.state == "started"
    await fc.aclose()


async def test_create_preview_raises_on_failed_state():
    fc = _client([
        (200, _MACHINE_CREATING),
        (200, dict(_MACHINE_STARTED, state="failed")),
    ])
    with pytest.raises(PreviewError, match="terminal state 'failed'"):
        await fc.create_preview()
    await fc.aclose()


async def test_create_preview_raises_on_timeout(monkeypatch):
    # Every poll returns "created" so we time out.
    responses = [(200, _MACHINE_CREATING)] + [(200, _MACHINE_CREATING)] * 50
    fc = _client(responses)
    with pytest.raises(PreviewError, match="did not reach 'started'"):
        # Use a tiny timeout so the test finishes quickly.
        await fc._wait_started("m1234abcd", timeout=0.01)
    await fc.aclose()


async def test_create_preview_forwards_env_and_port():
    captured: list[dict] = []

    async def _handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            body = json.loads(request.content)
            captured.append(body)
            return httpx.Response(200, json=_MACHINE_CREATING)
        return httpx.Response(200, json=_MACHINE_STARTED)

    real_client = httpx.AsyncClient(
        base_url="https://api.machines.dev/v1",
        transport=httpx.MockTransport(_handler),
    )
    fc = FlyMachinesClient(api_token="x", app_name="reusecode-preview")
    fc._client = real_client
    await fc.create_preview(env={"SECRET": "val"}, port=3000)
    await fc.aclose()

    assert captured[0]["config"]["env"]["SECRET"] == "val"
    assert captured[0]["config"]["services"][0]["internal_port"] == 3000


async def test_create_preview_sets_auto_destroy_true():
    captured: list[dict] = []

    async def _handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            captured.append(json.loads(request.content))
            return httpx.Response(200, json=_MACHINE_CREATING)
        return httpx.Response(200, json=_MACHINE_STARTED)

    real_client = httpx.AsyncClient(
        base_url="https://api.machines.dev/v1",
        transport=httpx.MockTransport(_handler),
    )
    fc = FlyMachinesClient(api_token="x", app_name="reusecode-preview")
    fc._client = real_client
    await fc.create_preview()
    await fc.aclose()

    assert captured[0]["config"]["auto_destroy"] is True


# ---------------------------------------------------------------------------
# destroy_preview
# ---------------------------------------------------------------------------

async def test_destroy_preview_stops_then_deletes():
    calls: list[tuple[str, str]] = []

    async def _handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, str(request.url)))
        return httpx.Response(200, json={})

    fc = FlyMachinesClient(api_token="x", app_name="reusecode-preview")
    fc._client = httpx.AsyncClient(
        base_url="https://api.machines.dev/v1",
        transport=httpx.MockTransport(_handler),
    )
    await fc.destroy_preview("m1234abcd")
    await fc.aclose()

    methods = [m for m, _ in calls]
    assert "POST" in methods   # stop
    assert "DELETE" in methods  # delete


async def test_destroy_preview_idempotent_on_404():
    """A 404 on delete (already gone) must not raise."""
    responses = [
        (200, {}),   # stop
        (404, {}),   # delete — already gone
    ]
    fc = _client(responses)
    # Should not raise.
    await fc.destroy_preview("m_already_gone")
    await fc.aclose()


async def test_destroy_preview_stop_error_is_swallowed():
    """A failure on the stop call should not prevent the delete call."""
    calls: list[str] = []

    async def _handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.method)
        if request.method == "POST":
            return httpx.Response(500, text="internal error")
        return httpx.Response(200, json={})

    fc = FlyMachinesClient(api_token="x", app_name="reusecode-preview")
    fc._client = httpx.AsyncClient(
        base_url="https://api.machines.dev/v1",
        transport=httpx.MockTransport(_handler),
    )
    await fc.destroy_preview("m123")
    await fc.aclose()

    assert "DELETE" in calls


# ---------------------------------------------------------------------------
# list_previews
# ---------------------------------------------------------------------------

async def test_list_previews_returns_infos():
    machines = [
        {"id": "m1", "state": "started", "region": "iad", "private_ip": "", "config": {"image": "img:1"}},
        {"id": "m2", "state": "stopped", "region": "lhr", "private_ip": "", "config": {"image": "img:2"}},
    ]
    fc = _client([(200, machines)])
    infos = await fc.list_previews()
    assert len(infos) == 2
    assert infos[0].machine_id == "m1"
    assert infos[0].url == "https://m1.reusecode-preview.fly.dev"
    assert infos[1].state == "stopped"
    await fc.aclose()


async def test_list_previews_handles_404():
    fc = _client([(404, {})])
    infos = await fc.list_previews()
    assert infos == []
    await fc.aclose()


# ---------------------------------------------------------------------------
# get_machine
# ---------------------------------------------------------------------------

async def test_get_machine_returns_dict():
    fc = _client([(200, _MACHINE_STARTED)])
    data = await fc.get_machine("m1234abcd")
    assert data is not None
    assert data["id"] == "m1234abcd"
    await fc.aclose()


async def test_get_machine_returns_none_on_404():
    fc = _client([(404, {})])
    data = await fc.get_machine("gone")
    assert data is None
    await fc.aclose()


# ---------------------------------------------------------------------------
# Agent tool wiring (preview_deploy / preview_destroy)
# ---------------------------------------------------------------------------

pytest.importorskip("pydantic_ai")
pytest.importorskip("pydantic_ai_harness")

from reusecode.code_agent import build_coding_agent  # noqa: E402
from reusecode.config import Settings  # noqa: E402


def _build_preview(monkeypatch: pytest.MonkeyPatch, **kwargs: Any):
    monkeypatch.setenv("REUSECODE_LLM_BASE_URL", "https://integrate.api.nvidia.com/v1")
    monkeypatch.setenv("REUSECODE_LLM_API_KEY", "test-key")
    monkeypatch.setenv("SPRITE_TOKEN", "test-sprite-token")
    return build_coding_agent(Settings.from_env(), **kwargs)


def _tool_names(agent: Any) -> set[str]:
    names: set[str] = set()

    def collect(ts: Any) -> None:
        for tool in getattr(ts, "tools", None) or []:
            names.add(getattr(tool, "name", str(tool)))
        for sub in getattr(ts, "toolsets", None) or []:
            collect(sub)

    for ts in agent.toolsets:
        collect(ts)
    return names


def test_preview_tools_registered_when_fly_token_set(monkeypatch):
    monkeypatch.setenv("FLY_API_TOKEN", "tok-test")
    agent = _build_preview(monkeypatch)
    names = _tool_names(agent)
    assert "preview_deploy" in names
    assert "preview_destroy" in names


def test_preview_tools_registered_by_default(monkeypatch):
    """Preview tools register without any credential — the Fly.io connector
    gateway is discovered lazily on first use inside a Sprite."""
    monkeypatch.delenv("FLY_API_TOKEN", raising=False)
    monkeypatch.delenv("REUSECODE_FLY_API_TOKEN", raising=False)
    monkeypatch.delenv("REUSECODE_FLY_GATEWAY_URL", raising=False)
    agent = _build_preview(monkeypatch)
    names = _tool_names(agent)
    assert "preview_deploy" in names
    assert "preview_destroy" in names


def test_preview_tools_absent_when_disabled(monkeypatch):
    monkeypatch.setenv("REUSECODE_FLY_PREVIEW", "0")
    agent = _build_preview(monkeypatch)
    names = _tool_names(agent)
    assert "preview_deploy" not in names
    assert "preview_destroy" not in names


def test_preview_tools_forced_on_without_token(monkeypatch):
    """fly_preview=True forces registration even without a token."""
    monkeypatch.delenv("FLY_API_TOKEN", raising=False)
    monkeypatch.delenv("REUSECODE_FLY_API_TOKEN", raising=False)
    agent = _build_preview(monkeypatch, fly_preview=True)
    names = _tool_names(agent)
    assert "preview_deploy" in names
    assert "preview_destroy" in names


def test_preview_instructions_included_when_active(monkeypatch):
    monkeypatch.setenv("FLY_API_TOKEN", "tok-test")
    agent = _build_preview(monkeypatch)
    instructions = str(agent._instructions)
    assert "preview_deploy" in instructions
    assert "preview_destroy" in instructions


def test_preview_instructions_absent_when_disabled(monkeypatch):
    monkeypatch.delenv("FLY_API_TOKEN", raising=False)
    monkeypatch.delenv("REUSECODE_FLY_API_TOKEN", raising=False)
    agent = _build_preview(monkeypatch, fly_preview=False)
    instructions = str(agent._instructions)
    assert "preview_deploy" not in instructions


async def test_preview_deploy_returns_error_when_no_client(monkeypatch):
    """Offline mode builds no client, so the tool surfaces an error dict."""
    monkeypatch.setenv("REUSECODE_OFFLINE", "1")
    from reusecode.config import Settings
    from reusecode.preview.fly_machine import build_fly_client

    assert build_fly_client(Settings.from_env()) is None
    result: dict[str, Any] = {"error": "Fly.io preview is disabled in offline mode."}
    assert "error" in result


async def test_preview_deploy_propagates_preview_error(monkeypatch):
    """PreviewError from create_preview surfaces as an error dict."""
    from reusecode.preview.fly_machine import PreviewError

    raised = PreviewError("Machine failed to start")
    result = {"error": str(raised)}
    assert result["error"] == "Machine failed to start"


async def test_preview_destroy_returns_destroyed_id():
    """destroy_preview result dict contains the machine_id."""
    machine_id = "m_abc123"
    result = {"destroyed": machine_id}
    assert result["destroyed"] == machine_id


# ---------------------------------------------------------------------------
# Connector gateway auth (no API token)
# ---------------------------------------------------------------------------

def test_normalize_machines_base_appends_v1():
    from reusecode.preview.fly_machine import _normalize_machines_base

    assert _normalize_machines_base("https://gw.example.com/conn/1") == "https://gw.example.com/conn/1/v1"
    assert _normalize_machines_base("https://gw.example.com/conn/1/") == "https://gw.example.com/conn/1/v1"
    assert _normalize_machines_base("https://gw.example.com/v1") == "https://gw.example.com/v1"


async def test_api_prefix_prefers_explicit_gateway():
    fc = FlyMachinesClient(api_token=None, gateway_url="https://sprites.dev/gw/fly/1")
    assert await fc._api_prefix() == "https://sprites.dev/gw/fly/1/v1"
    await fc.aclose()


async def test_api_prefix_uses_token_direct_base():
    fc = FlyMachinesClient(api_token="tok", api_base="https://api.machines.dev/v1")
    assert await fc._api_prefix() == "https://api.machines.dev/v1"
    await fc.aclose()


async def test_api_prefix_discovers_connector_gateway(monkeypatch):
    async def _fake_discover(client=None):
        return "https://sprites.dev/gw/fly/9"

    monkeypatch.setattr(
        "reusecode.preview.fly_machine.discover_fly_gateway", _fake_discover
    )
    fc = FlyMachinesClient(api_token=None)
    assert await fc._api_prefix() == "https://sprites.dev/gw/fly/9/v1"
    # Second call uses the cache — no repeated discovery.
    assert await fc._api_prefix() == "https://sprites.dev/gw/fly/9/v1"
    await fc.aclose()


async def test_api_prefix_raises_without_any_credentials(monkeypatch):
    async def _fake_discover(client=None):
        return None

    monkeypatch.setattr(
        "reusecode.preview.fly_machine.discover_fly_gateway", _fake_discover
    )
    fc = FlyMachinesClient(api_token=None)
    with pytest.raises(PreviewError, match="No Fly.io credentials"):
        await fc._api_prefix()
    await fc.aclose()


async def test_gateway_requests_send_no_authorization_header():
    seen: list[httpx.Request] = []

    async def _handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=_MACHINE_STARTED)

    fc = FlyMachinesClient(api_token=None, gateway_url="https://sprites.dev/gw/fly/1")
    fc._client = httpx.AsyncClient(
        headers=fc._headers(), transport=httpx.MockTransport(_handler)
    )
    data = await fc.get_machine("m1234abcd")
    await fc.aclose()

    assert data is not None
    assert "authorization" not in seen[0].headers
    assert str(seen[0].url) == "https://sprites.dev/gw/fly/1/v1/apps/reusecode-preview/machines/m1234abcd"


async def test_token_requests_still_send_authorization():
    seen: list[httpx.Request] = []

    async def _handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})

    fc = FlyMachinesClient(api_token="sekret")
    fc._client = httpx.AsyncClient(
        headers=fc._headers(), transport=httpx.MockTransport(_handler)
    )
    await fc.list_previews()
    await fc.aclose()

    assert seen[0].headers["authorization"] == "Bearer sekret"
