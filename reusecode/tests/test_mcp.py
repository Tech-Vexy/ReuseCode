"""MCP server: tool surface, bearer auth, and offline pipeline runs.

Everything runs against the bundled fixtures - no network, no Sprite.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from reusecode.agent import ReuseCodeAgent
from reusecode.config import Settings, WorkspacePaths
from reusecode.connectors.github import FixtureGitHubConnector
from reusecode.mcp_server import BearerTokenMiddleware, build_server, run_server

IDEA = (
    "Offline-first school management system for a single school, built with "
    "Python and SQLite. Needs student registration, role-based access control "
    "and academic reporting."
)


@pytest.fixture
def mcp_server(agent: ReuseCodeAgent):
    return build_server(agent=agent)


async def _call(mcp, name: str, arguments: dict) -> str:
    from fastmcp import Client

    async with Client(mcp) as client:
        result = await client.call_tool(name, arguments)
    if result.is_error:
        raise AssertionError(f"tool {name} failed: {result.content}")
    content = result.content[0].text if result.content else ""
    return content


@pytest.mark.asyncio
async def test_tool_definitions(mcp_server) -> None:
    tools = {t.name for t in await mcp_server.list_tools()}
    assert {
        "verify_connector",
        "define_requirements",
        "search_repos",
        "inspect_repo",
        "score_repo",
        "check_reuse",
        "start_reuse_check",
        "reuse_check_status",
        "repo_info",
        "generate_report",
    } <= tools


@pytest.mark.asyncio
async def test_define_and_search(mcp_server) -> None:
    spec_raw = await _call(
        mcp_server,
        "define_requirements",
        {"idea": IDEA, "features": [{"name": "RBAC", "priority": "critical"}]},
    )
    spec = json.loads(spec_raw)
    assert spec["raw_idea"] == IDEA

    discovery_raw = await _call(mcp_server, "search_repos", {"idea": IDEA})
    discovery = json.loads(discovery_raw)
    assert discovery["discovery"]["candidates"]


@pytest.mark.asyncio
async def test_inspect_and_score(mcp_server) -> None:
    await _call(mcp_server, "search_repos", {"idea": IDEA})
    # The fixture shortlist's top candidate is discoverable offline.
    info_raw = await _call(
        mcp_server, "inspect_repo", {"full_name": "openschool/openschool", "idea": IDEA}
    )
    inspection = json.loads(info_raw)
    assert inspection["full_name"] == "openschool/openschool"

    score_raw = await _call(
        mcp_server, "score_repo", {"full_name": "openschool/openschool", "idea": IDEA}
    )
    evaluation = json.loads(score_raw)
    assert evaluation["verdict"] in {"Use", "Fork", "Combine", "Build", "InsufficientEvidence"}


@pytest.mark.asyncio
async def test_check_reuse_and_report(mcp_server, tmp_path: Path) -> None:
    report_raw = await _call(mcp_server, "check_reuse", {"idea": IDEA})
    report = json.loads(report_raw)
    assert report["plan"]["recommended_verdict"]

    out_raw = await _call(mcp_server, "generate_report", {})
    out = json.loads(out_raw)
    assert out["plan_path"].endswith("REUSE_PLAN.md")


@pytest.mark.asyncio
async def test_reuse_check_job_lifecycle(mcp_server) -> None:
    """start_reuse_check returns immediately; reuse_check_status polls to done."""
    import asyncio

    started = json.loads(await _call(mcp_server, "start_reuse_check", {"idea": IDEA}))
    assert started["status"] == "running"
    job_id = started["job_id"]

    deadline = asyncio.get_event_loop().time() + 60
    status = {}
    while asyncio.get_event_loop().time() < deadline:
        status = json.loads(await _call(mcp_server, "reuse_check_status", {"job_id": job_id}))
        if status["status"] != "running":
            break
        await asyncio.sleep(0.05)
    assert status["status"] == "done", status
    assert status["result"]["plan"]["recommended_verdict"]

    missing = json.loads(await _call(mcp_server, "reuse_check_status", {"job_id": "nope"}))
    assert missing["status"] == "unknown"


def test_http_transport_requires_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REUSECODE_MCP_TOKEN", raising=False)
    with pytest.raises(SystemExit):
        run_server(transport="http", token=None)


def _asgi_app(scope, receive, send):  # pragma: no cover - trivial passthrough
    raise AssertionError("app should not be reached")


async def _ok_app(scope, receive, send):
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})


@pytest.mark.asyncio
async def test_bearer_middleware() -> None:
    import httpx

    app = BearerTokenMiddleware(_ok_app, token="s3cret")
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
        # No token -> 401
        resp = await client.post("/mcp", json={})
        assert resp.status_code == 401
        # Wrong token -> 401
        resp = await client.post("/mcp", json={}, headers={"X-ReuseCode-Token": "nope"})
        assert resp.status_code == 401
        # X-ReuseCode-Token -> 200 (coexists with sprite Authorization header)
        resp = await client.post(
            "/mcp",
            json={},
            headers={"X-ReuseCode-Token": "s3cret", "Authorization": "Bearer sprite-token"},
        )
        assert resp.status_code == 200
        # Authorization Bearer -> 200
        resp = await client.post("/mcp", json={}, headers={"Authorization": "Bearer s3cret"})
        assert resp.status_code == 200
