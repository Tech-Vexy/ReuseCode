"""MCP server exposing the ReuseCode pipeline as tools.

Runs inside a Fly.io Sprite so connector calls authenticate by the Sprite's
request signature (the same reason ``reusecode run`` execs inside the Sprite).
Tools wrap :class:`ReuseCodeAgent`; ``check_reuse`` runs the full
 discover -> inspect -> evaluate -> plan pipeline with ``implement=False``.

Transports:

* ``stdio`` - for local MCP clients (no auth needed; the transport is the
  trust boundary).
* ``http``  - Streamable HTTP on ``/mcp``. Requires ``REUSECODE_MCP_TOKEN``:
  every request must carry it as ``X-ReuseCode-Token`` (used when the Sprite
  URL itself already demands ``Authorization: Bearer <sprite token>``) or as
  ``Authorization: Bearer <token>``. The server refuses to start without a
  token so it is never exposed unauthenticated.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import os
import time
import uuid
from typing import Any

__all__ = ["build_server", "run_server", "BearerTokenMiddleware"]

# Completed/failed reuse-check jobs are retained for an hour so clients can
# poll at their own pace; older entries are pruned on each new job.
_JOB_TTL_SECONDS = 3600.0
_MAX_JOBS = 50


def _pack(payload: object) -> str:
    if hasattr(payload, "model_dump_json"):
        return payload.model_dump_json(indent=2)
    return json.dumps(payload, indent=2, default=str)


def build_server(agent: Any | None = None) -> Any:
    """Build the FastMCP server. ``agent`` is injectable for tests."""
    from fastmcp import FastMCP

    from .agent import ReuseCodeAgent

    mcp = FastMCP("reusecode")
    state: dict[str, Any] = {
        "agent": agent,
        "jobs": {},
        # The agent keeps per-run state (_spec, _evaluations, ...), so every
        # tool call is serialised to keep concurrent MCP sessions coherent.
        "lock": asyncio.Lock(),
    }

    def _agent() -> Any:
        if state["agent"] is None:
            state["agent"] = ReuseCodeAgent()
        return state["agent"]

    def _prune_jobs() -> None:
        jobs = state["jobs"]
        now = time.monotonic()
        expired = [k for k, j in jobs.items() if now - j["created"] > _JOB_TTL_SECONDS]
        for key in expired:
            jobs.pop(key, None)
        while len(jobs) > _MAX_JOBS:
            jobs.pop(next(iter(jobs)), None)

    async def _run_reuse_job(job_id: str, idea: str) -> None:
        try:
            async with state["lock"]:
                report = await _agent().run(idea, implement=False)
            state["jobs"][job_id].update(
                {"status": "done", "result": report.model_dump(mode="json")}
            )
        except Exception as exc:  # surfaced to pollers, never crashes the server
            state["jobs"][job_id].update({"status": "error", "error": str(exc)})

    @mcp.tool
    async def verify_connector() -> str:
        """Probe the repository connectors (GitHub/Bitbucket gateways) and report reachable routes."""
        async with state["lock"]:
            return _pack(await _agent().verify_connector())

    @mcp.tool
    async def define_requirements(
        idea: str,
        title: str = "",
        features: list[dict[str, Any]] | None = None,
        preferred_stack: list[str] | None = None,
        constraints: list[str] | None = None,
        search_queries: list[str] | None = None,
    ) -> str:
        """Set concrete domain requirements before repository search.

        ``features`` is a list of objects with ``name``, optional
        ``description`` and ``priority`` (critical|high|medium|low). Call this
        when heuristic decomposition of ``idea`` is too vague.
        """
        async with state["lock"]:
            spec = _agent().define_requirements(
                idea,
                title=title,
                features=features,
                preferred_stack=preferred_stack,
                constraints=constraints,
                search_queries=search_queries,
            )
        return _pack(spec.model_dump())

    @mcp.tool
    async def search_repos(idea: str) -> str:
        """Decompose an idea into requirements and discover candidate repositories."""
        async with state["lock"]:
            spec, discovery = await _agent().search_repos(idea)
        return _pack({"spec": spec.model_dump(), "discovery": discovery.model_dump()})

    @mcp.tool
    async def inspect_repo(full_name: str, deep: bool = False, idea: str = "") -> str:
        """Inspect a repository's structure and files. ``deep=True`` reads targeted source."""
        async with state["lock"]:
            agent = _agent()
            spec = agent.resolve_spec(idea) if idea or agent._spec is not None else None
            return _pack(await agent.inspect_repo(full_name, deep=deep, spec=spec))

    @mcp.tool
    async def score_repo(full_name: str, idea: str) -> str:
        """Evaluate a repository's feature coverage and suitability, including a verdict."""
        async with state["lock"]:
            agent = _agent()
            spec = agent.resolve_spec(idea)
            return _pack(await agent.score_repo(full_name, spec))

    @mcp.tool
    async def check_reuse(idea: str) -> str:
        """Run the full reuse pipeline for an idea (discover, evaluate, plan) without implementing.

        Synchronous and can take minutes. For clients with short request
        timeouts (e.g. Forge functions), prefer ``start_reuse_check`` and
        poll ``reuse_check_status``.
        """
        async with state["lock"]:
            report = await _agent().run(idea, implement=False)
        return _pack(report.model_dump(mode="json"))

    @mcp.tool
    async def start_reuse_check(idea: str) -> str:
        """Start the full reuse pipeline in the background and return a job id.

        The pipeline takes minutes; poll ``reuse_check_status`` with the
        returned ``job_id`` until ``status`` is ``done`` or ``error``.
        """
        job_id = uuid.uuid4().hex[:12]
        _prune_jobs()
        state["jobs"][job_id] = {"status": "running", "idea": idea, "created": time.monotonic()}
        asyncio.create_task(_run_reuse_job(job_id, idea))
        return _pack({"job_id": job_id, "status": "running"})

    @mcp.tool
    async def reuse_check_status(job_id: str) -> str:
        """Return the status (and final report when done) of a ``start_reuse_check`` job."""
        job = state["jobs"].get(job_id)
        if job is None:
            return _pack({"status": "unknown", "error": f"no job {job_id!r}"})
        payload: dict[str, Any] = {"status": job["status"], "job_id": job_id}
        if job["status"] == "done":
            payload["result"] = job["result"]
        elif job["status"] == "error":
            payload["error"] = job["error"]
        return _pack(payload)

    @mcp.tool
    async def repo_info(full_name: str) -> str:
        """Fetch a repository's metadata (language, license, activity) — a fast single lookup."""
        async with state["lock"]:
            return _pack((await _agent().repo_info(full_name)).model_dump())

    @mcp.tool
    async def generate_report(idea: str = "") -> str:
        """Write REUSE_PLAN.md for the current run and return its path.

        Runs the pipeline first when no plan exists yet (same as
        ``check_reuse``), so it can be called standalone with ``idea``.
        """
        async with state["lock"]:
            agent = _agent()
            if agent._last_plan is None:
                if not idea:
                    raise RuntimeError("no plan yet; pass an idea or call check_reuse first")
                await agent.run(idea, implement=False)
            plan = agent._last_plan
            if plan is None:  # pragma: no cover - run() always builds a plan
                raise RuntimeError("pipeline produced no plan")
            path = agent.generate_report(plan)
        return _pack({"plan_path": str(path), "recommended_verdict": plan.recommended_verdict})

    return mcp


class BearerTokenMiddleware:
    """ASGI middleware requiring a shared bearer token on every HTTP request.

    Accepts the token as ``X-ReuseCode-Token`` (so it can coexist with the
    Sprite URL's own ``Authorization: Bearer <sprite token>`` edge auth) or as
    ``Authorization: Bearer <token>``. Comparison is constant-time.
    """

    def __init__(self, app: Any, token: str) -> None:
        self.app = app
        self._token = token

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        candidates = [
            headers.get(b"x-reusecode-token", b""),
            headers.get(b"authorization", b"").removeprefix(b"Bearer "),
        ]
        if not any(hmac.compare_digest(c.decode("latin-1"), self._token) for c in candidates if c):
            body = b'{"error":"unauthorized"}'
            await send(
                {
                    "type": "http.response.start",
                    "status": 401,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode()),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return
        await self.app(scope, receive, send)


def run_server(
    *,
    transport: str = "http",
    host: str = "127.0.0.1",
    port: int = 8080,
    token: str | None = None,
    offline: bool | None = None,
) -> None:
    """Serve the MCP endpoint. Blocks until interrupted."""
    from .config import Settings

    settings = Settings.from_env()
    if offline:
        os.environ["REUSECODE_OFFLINE"] = "1"

    if transport == "stdio":
        build_server().run(transport="stdio", show_banner=False)
        return
    if transport not in {"http", "streamable-http"}:
        raise ValueError(f"unknown transport: {transport!r}")

    token = token or settings.mcp_token
    if not token:
        raise SystemExit(
            "HTTP transport requires REUSECODE_MCP_TOKEN so the endpoint is never "
            "exposed unauthenticated. Use --transport stdio for local clients."
        )
    from starlette.middleware import Middleware

    build_server().run(
        transport="http",
        host=host,
        port=port,
        path="/mcp",
        json_response=True,
        stateless_http=True,
        middleware=[Middleware(BearerTokenMiddleware, token=token)],
        show_banner=False,
    )
