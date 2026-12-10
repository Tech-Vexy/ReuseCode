"""Command line and web entrypoints.

    reusecode verify                      # probe the Sprites GitHub Connector
    reusecode run "an idea" [--offline]   # run the full pipeline
    reusecode experiment [--offline]      # from-scratch vs ReuseCode baseline
    reusecode web [--engine auto]         # idea intake web chat
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import hmac
import json
import mimetypes
import os
import re
import shlex
import socket
import struct
import sys
import threading
import time
from collections.abc import Iterable
from datetime import UTC
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .agent import ReuseCodeAgent
from .chat_page import CHAT_PAGE as _CHAT_PAGE
from .config import Settings, WorkspacePaths
from .schemas import RunReport

__all__ = ["cli", "main", "format_report"]


def _configure_env(args: argparse.Namespace) -> None:
    if getattr(args, "offline", False):
        os.environ["REUSECODE_OFFLINE"] = "1"
    if getattr(args, "root", None):
        os.environ["REUSECODE_ROOT"] = args.root


def format_report(report: RunReport) -> str:
    """Render a concise text summary of a run."""
    status = report.connector_status or {}
    lines: list[str] = []
    lines.append("=" * 72)
    lines.append(f"ReuseCode report - {report.spec.title}")
    lines.append("=" * 72)
    lines.append(f"Connector: {status.get('backend', '?')} reachable={status.get('reachable')} "
                 f"credential={status.get('credential_location', '?')}")
    lines.append(f"Queries ({len(report.discovery.queries)}): " + " | ".join(report.discovery.queries))
    lines.append(
        f"Candidates: {report.discovery.raw_candidates} raw -> {report.discovery.deduplicated} unique -> "
        f"{len(report.discovery.shortlist)} shortlisted"
    )
    lines.append("-" * 72)
    lines.append("Requirements:")
    for feature in report.spec.features:
        lines.append(f"  - [{feature.priority}] {feature.name}")
    lines.append("-" * 72)
    lines.append("Evaluations:")
    for evaluation in sorted(report.evaluations, key=lambda e: e.score, reverse=True):
        lines.append(
            f"  {evaluation.full_name:42s} score={evaluation.score:6.2f} "
            f"verdict={evaluation.verdict:20s} licence={evaluation.license_spdx or 'unknown'}"
        )
        for fit in evaluation.feature_breakdown:
            lines.append(f"      {fit.feature_name:32s} {fit.status:8s} ({fit.evidence_type} @ {fit.evidence_location})")
    if report.plan is not None:
        lines.append("-" * 72)
        lines.append(f"RECOMMENDATION: {report.plan.recommended_verdict}")
        if report.plan.recommended_repository:
            lines.append(f"Foundation: {report.plan.recommended_repository} @ {report.plan.recommended_commit}")
        lines.append(report.plan.summary)
    if report.implementation is not None:
        impl = report.implementation
        lines.append("-" * 72)
        lines.append("Implementation (fork & adapt):")
        lines.append(f"  repository: {impl.repository}")
        lines.append(f"  baseline build ok: {impl.baseline_build} (tests {impl.baseline_tests_passed} passed)")
        lines.append(f"  implemented: {impl.implemented_feature}")
        lines.append(f"  files changed: {', '.join(impl.files_changed) or 'none'} (+{impl.lines_added} lines)")
        lines.append(f"  after: build={impl.build_success} tests_passed={impl.tests_passed} failed={impl.tests_failed}")
        lines.append(f"  working result: {impl.working_result}")
        for note in impl.notes:
            lines.append(f"  note: {note}")
    if report.metrics is not None:
        metrics = report.metrics
        lines.append("-" * 72)
        lines.append(
            f"Metrics: wall_clock={metrics.wall_clock_seconds}s input_tokens={metrics.input_tokens} "
            f"output_tokens={metrics.output_tokens} loc_written={metrics.lines_of_code_written} "
            f"reused_loc={metrics.reused_lines_of_code}"
        )
    if report.plan_path:
        lines.append("-" * 72)
        lines.append(f"Plan written to: {report.plan_path}")
    lines.append("=" * 72)
    return "\n".join(lines)


def _cmd_verify(args: argparse.Namespace) -> int:
    async def _verify():
        agent = ReuseCodeAgent()
        try:
            return await agent.verify_connector()
        finally:
            await agent.aclose()

    status = asyncio.run(_verify())
    print(json.dumps(status.model_dump(), indent=2))
    if not status.reachable:
        print(
            "\nGitHub is not reachable. Run inside a Sprite with the connector granted, "
            "or configure REUSECODE_GITHUB_TOKEN / REUSECODE_GITHUB_GATEWAY_URL.",
            file=sys.stderr,
        )
        return 1
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    async def _run():
        agent = ReuseCodeAgent()
        try:
            return await agent.run(args.idea, implement=not args.no_implement)
        finally:
            await agent.aclose()

    report = asyncio.run(_run())
    if args.json:
        print(report.model_dump_json(indent=2))
    else:
        print(format_report(report))
    return 0


def _cmd_experiment(args: argparse.Namespace) -> int:
    from .baseline.experiment import run_all
    from .baseline.report import compact_summary, render_experiment_markdown

    results = asyncio.run(run_all())
    markdown = render_experiment_markdown(results)

    paths = WorkspacePaths()
    paths.ensure()
    baseline_path = paths.root / "BASELINE.md"
    baseline_path.write_text(markdown, encoding="utf-8")

    if args.json:
        print(json.dumps([result.model_dump(mode="json") for result in results], indent=2))
    else:
        print(compact_summary(results))
        print(f"\nBaseline report written to: {baseline_path}")
    return 0


async def _run_sprite_pipeline(idea: str, *, implement: bool) -> RunReport:
    """Sync this deployment to its Sprite and run research there."""
    from .sprites import SpritesError

    settings = Settings.from_env()
    client = _sprites_client()
    name = settings.sprite_name
    remote = settings.sprite_remote_dir
    try:
        await client.ensure_sprite(name)
        pushed = await _push_source(client, name, remote)
        if not pushed.ok:
            raise SpritesError(f"could not sync ReuseCode to Sprite {name}: {pushed.stderr or pushed.raw}")

        checkpoint_id: str | None = None
        if implement and settings.sprite_checkpoint:
            try:
                checkpoint_id = await client.create_checkpoint(
                    name, f"pre-implement: {idea[:60]}"
                )
            except SpritesError:
                checkpoint_id = None

        script = (
            _sprite_bootstrap(remote)
            + '.venv/bin/reusecode run "$REUSECODE_IDEA" --json'
        )
        if not implement:
            script += " --no-implement"
        result = await client.exec(
            name,
            ["bash", "-c", script],
            env={
                "REUSECODE_IDEA": idea,
                "REUSECODE_ROOT": "/work",
                "REUSECODE_OFFLINE": "0",
            },
            timeout=1800,
        )
        if not result.ok:
            reason = "Sprite run timed out" if result.timed_out else (result.stderr or result.stdout)
            hint = (
                f" Snapshot before this run: {checkpoint_id}; "
                f"rewind with `reusecode sprite checkpoint restore {checkpoint_id} --yes`."
                if checkpoint_id
                else ""
            )
            raise SpritesError(f"ReuseCode failed inside Sprite {name}: {reason[-1200:]}{hint}")
        try:
            return RunReport.model_validate_json(result.stdout)
        except Exception as exc:
            raise SpritesError(f"Sprite {name} returned an invalid run report: {result.stdout[-1200:]}") from exc
    finally:
        await client.aclose()


def _llm_api_key() -> str | None:
    """API key for the configured OpenAI-compatible model endpoint."""
    return (
        os.environ.get("REUSECODE_LLM_API_KEY")
        or os.environ.get("NVIDIA_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
        or None
    )


def _llm_env(settings: Settings) -> dict[str, str]:
    """Environment forwarded to the Sprite so its agent uses the same LLM endpoint."""
    env = {
        "REUSECODE_LLM_BASE_URL": settings.llm_base_url,
        "REUSECODE_MODEL": settings.agent_model or settings.model_name,
    }
    key = settings.llm_api_key or _llm_api_key()
    if not key and os.environ.get("REUSECODE_LLM_BASE_URL"):
        # Connector mode: REUSECODE_LLM_BASE_URL points at a Sprites connector
        # gateway that attaches the credential in flight, so a placeholder
        # satisfies the OpenAI client's auth requirement.
        key = "sprites-connector"
    if key:
        env["REUSECODE_LLM_API_KEY"] = key
        env["NVIDIA_API_KEY"] = key
        env["OPENAI_API_KEY"] = key
    return env


def _llm_configured() -> bool:
    """True when a model key exists or a connector gateway URL is configured."""
    return bool(_llm_api_key() or os.environ.get("REUSECODE_LLM_BASE_URL"))


def _sprite_bootstrap(remote: str) -> str:
    """Bash prologue that installs the Sprite venv only when deps changed.

    The Sprite filesystem persists, so ``.venv`` survives between turns. A
    sha256 stamp of ``pyproject.toml`` decides whether ``uv pip install`` can
    be skipped entirely - this turns a multi-minute setup into a no-op.
    """
    return (
        f"cd -- {shlex.quote(remote)} || exit 1\n"
        '_stamp=".reusecode-deps.sha256"\n'
        "_cur=$(sha256sum pyproject.toml 2>/dev/null | awk '{print $1}')\n"
        'if [ ! -x .venv/bin/python ] || [ "$(cat "$_stamp" 2>/dev/null)" != "$_cur" ]; then\n'
        "  if ! command -v uv >/dev/null 2>&1; then "
        "pip install --user -q uv || python3 -m pip install --user -q uv; fi\n"
        '  export PATH="$HOME/.local/bin:$PATH"\n'
        "  uv venv --python python3 .venv >/dev/null 2>&1 || true\n"
        '  uv pip install --python .venv/bin/python -q -e ".[agent,dev]"\n'
        '  echo "$_cur" > "$_stamp"\n'
        "fi\n"
    )


async def _push_source(client, name: str, remote: str):
    """Push the source tree only when its content fingerprint changed.

    A marker file inside the Sprite records the last pushed fingerprint, so
    repeat chat turns skip the tar+upload entirely. The marker lives on the
    Sprite disk, so a recreated Sprite correctly triggers a fresh push.
    """
    from .sprites import ExecResult, SpritesError, archive_fingerprint

    fingerprint = archive_fingerprint(_project_root())
    marker = f"{remote.rstrip('/')}/.reusecode-source.sha256"
    try:
        existing = (await client.read_file(name, marker)).decode("utf-8", "replace").strip()
    except SpritesError:
        existing = ""
    if existing == fingerprint:
        return ExecResult(argv=[], returncode=0, stdout="source unchanged", raw="unchanged")
    result = await client.push_directory(name, _project_root(), remote)
    if result.ok:
        try:
            await client.write_file(name, marker, fingerprint.encode("utf-8"))
        except SpritesError:
            pass
    return result


_MCP_SERVICE_NAME = "reusecode-mcp"
_MCP_PORT = 8080


async def _ensure_sprite_mcp(client, settings, remote: str | None = None) -> dict:
    """Register the ReuseCode MCP server as a Sprite service.

    Services are restarted by the platform whenever the Sprite wakes, so the
    MCP endpoint survives hibernation (unlike a bare ``exec`` process). The
    Sprite URL stays private (``sprite`` auth): the Fly web app's ``/mcp``
    pass-through supplies the Sprites bearer token server-side, and the MCP
    bearer token travels in ``X-ReuseCode-Token`` so the two never collide on
    ``Authorization``.

    Requires ``REUSECODE_MCP_TOKEN``; without it the service is not created
    (the HTTP server refuses to run unauthenticated anyway).
    """
    from .sprites import SpritesError

    name = settings.sprite_name
    remote = remote or settings.sprite_remote_dir
    info: dict = {"service": _MCP_SERVICE_NAME, "enabled": bool(settings.mcp_token)}
    if not settings.mcp_token:
        info["detail"] = "REUSECODE_MCP_TOKEN is not set; MCP service not started"
        return info

    # The service command needs the project venv; the bootstrap is a cheap
    # no-op when the dependency stamp is unchanged.
    boot = await client.exec(
        name, ["bash", "-c", _sprite_bootstrap(remote) + "true"], timeout=900
    )
    if not boot.ok:
        raise SpritesError(
            f"Sprite bootstrap failed before MCP setup: {(boot.stderr or boot.stdout)[-400:]}"
        )

    env = {
        "REUSECODE_MCP_TOKEN": settings.mcp_token,
        "REUSECODE_ROOT": "/work/mcp",
        "REUSECODE_OFFLINE": "0",
        **_llm_env(settings),
    }
    await client.upsert_service(
        name,
        _MCP_SERVICE_NAME,
        cmd=f"{remote}/.venv/bin/reusecode",
        args=["mcp", "--transport", "http", "--host", "0.0.0.0", "--port", str(_MCP_PORT)],
        env=env,
        http_port=_MCP_PORT,
        cwd=remote,
    )
    try:
        await client.start_service(name, _MCP_SERVICE_NAME)
    except SpritesError:
        pass  # already running
    await client.set_url_auth(name, "sprite")

    sprite = await client.get_sprite(name)
    info["url"] = (sprite.url if sprite else "") or ""
    info["mcp_path"] = "/mcp"
    return info


def _session_slug(session_id: str) -> str:
    """Sanitize a client session id into a safe workspace directory name."""
    slug = re.sub(r"[^A-Za-z0-9_-]", "", session_id or "")[:64]
    return slug or "default"


_CHAT_LOCKS: dict[str, threading.Lock] = {}
_CHAT_LOCKS_GUARD = threading.Lock()


def _chat_lock(session_id: str) -> threading.Lock:
    """One in-flight agent turn per chat session (workspaces are per-session)."""
    with _CHAT_LOCKS_GUARD:
        lock = _CHAT_LOCKS.get(session_id)
        if lock is None:
            lock = threading.Lock()
            _CHAT_LOCKS[session_id] = lock
        return lock


async def _run_sprite_agent(
    message: str,
    message_history: str = "",
    session_id: str = "",
    workspace_ref: dict | None = None,
) -> dict:
    """Run one LLM coding-agent turn inside the configured Sprite."""
    from .sprites import SpritesError

    settings = Settings.from_env()
    if not _llm_configured():
        raise SpritesError(
            "No model access configured. Add NVIDIA_API_KEY (or OPENAI_API_KEY / "
            "REUSECODE_LLM_API_KEY) as a Fly Machine secret, or set "
            "REUSECODE_LLM_BASE_URL to a Sprites connector gateway URL."
        )

    # Forward Gemini connector overrides too: when set, the Sprite-side agent
    # can prefer the Gemini Sprites Connector gateway over the LLM endpoint.
    google_key = os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY") or ""
    if settings.gemini_gateway_url:
        _llm_extra = {"REUSECODE_GEMINI_GATEWAY_URL": settings.gemini_gateway_url}
    elif google_key:
        _llm_extra = {"GOOGLE_API_KEY": google_key}
    else:
        _llm_extra = {}

    slug = _session_slug(session_id)
    client = _sprites_client()
    try:
        await client.ensure_sprite(settings.sprite_name)
        pushed = await _push_source(client, settings.sprite_name, settings.sprite_remote_dir)
        if not pushed.ok:
            raise SpritesError(
                f"could not sync ReuseCode to Sprite {settings.sprite_name}: {pushed.stderr or pushed.raw}"
            )

        remote = settings.sprite_remote_dir
        script = (
            _sprite_bootstrap(remote)
            + ".venv/bin/reusecode agent-chat"
        )
        result = await client.exec(
            settings.sprite_name,
            ["bash", "-c", script],
            env={
                **_llm_env(settings),
                **_llm_extra,
                "REUSECODE_CHAT_REQUEST": json.dumps(
                    {
                        "message": message,
                        "message_history": message_history,
                        "session_id": slug,
                        "workspace_ref": workspace_ref,
                    },
                    separators=(",", ":"),
                ),
                "REUSECODE_ROOT": f"/work/chats/{slug}",
                "REUSECODE_OFFLINE": "0",
            },
            timeout=1800,
        )
        if not result.ok:
            reason = "Sprite agent timed out" if result.timed_out else (result.stderr or result.stdout)
            raise SpritesError(f"Coding agent failed inside Sprite {settings.sprite_name}: {reason[-2000:]}")
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise SpritesError(f"Sprite returned an invalid agent response: {result.stdout[-1200:]}") from exc
    finally:
        await client.aclose()


def _trim_history_json(raw: str, max_messages: int, max_chars: int) -> str:
    """Drop oldest request/response pairs until history fits the budgets.

    Pydantic-ai histories alternate ``request``/``response`` messages, so pairs
    are removed together to keep tool-call/return bookkeeping valid. Returns
    the original string untouched when it is not a JSON list or already fits.
    """
    try:
        messages = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return raw
    if not isinstance(messages, list) or not messages:
        return raw

    def _size(msg: object) -> int:
        return len(json.dumps(msg, default=str))

    total = sum(_size(m) for m in messages)
    if len(messages) <= max_messages and total <= max_chars:
        return raw
    while len(messages) > 1 and (len(messages) > max_messages or total > max_chars):
        head = messages[0] if isinstance(messages[0], dict) else {}
        nxt = messages[1] if len(messages) > 1 and isinstance(messages[1], dict) else {}
        drop = 1
        if head.get("kind") == "request" and nxt.get("kind") == "response":
            drop = 2
        for _ in range(drop):
            if messages:
                total -= _size(messages.pop(0))
    return json.dumps(messages, default=str)


def _flow_content_text(content: object) -> str:
    """Flatten a ToolReturnPart content payload to plain text."""
    if isinstance(content, str):
        return content
    if not isinstance(content, Iterable) or isinstance(content, (bytes, dict)):
        return str(content)
    parts = []
    for item in content:
        inner = getattr(item, "content", item)
        parts.append(inner if isinstance(inner, str) else str(inner))
    return "\n".join(parts)


def _agent_flow(messages: list) -> list[dict]:
    """Build an ordered agent trace (LLM text, tool calls, tool results).

    Walks the pydantic-ai messages produced during a run and emits compact,
    JSON-safe step dicts the chat UI renders as a collapsible trace.
    """
    flow: list[dict] = []
    for msg in messages:
        is_response = getattr(msg, "kind", "") == "response"
        for part in getattr(msg, "parts", []):
            kind = getattr(part, "part_kind", "")
            if kind == "tool-call":
                args = getattr(part, "args", None)
                args_text = args if isinstance(args, str) else json.dumps(args, default=str)
                flow.append({
                    "type": "tool_call",
                    "name": getattr(part, "tool_name", ""),
                    "args": (args_text or "")[:400],
                })
            elif kind == "tool-return":
                flow.append({
                    "type": "tool_result",
                    "name": getattr(part, "tool_name", ""),
                    "outcome": getattr(part, "outcome", "") or "",
                    "preview": _flow_content_text(getattr(part, "content", ""))[:300],
                })
            elif kind == "text" and is_response:
                text = (getattr(part, "content", "") or "").strip()
                if text:
                    flow.append({"type": "llm_text", "text": text[:500]})
    return flow


def _session_index_path() -> Path:
    """Shared session index inside the Sprite's chats directory."""
    root = Path(os.environ.get("REUSECODE_ROOT") or "/work")
    return root.parent / "_index.jsonl"


def _update_session_index(session_id: str, title: str) -> None:
    """Upsert {id,title,updated} into the shared JSONL session index."""
    try:
        from datetime import datetime

        path = _session_index_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        entries: dict[str, dict] = {}
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                try:
                    entry = json.loads(line)
                    if isinstance(entry, dict) and entry.get("id"):
                        entries[entry["id"]] = entry
                except json.JSONDecodeError:
                    continue
        existing = entries.get(session_id) or {}
        entries[session_id] = {
            "id": session_id,
            "title": existing.get("title") or title or session_id,
            "updated": datetime.now(UTC).isoformat(),
        }
        path.write_text(
            "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries.values()),
            encoding="utf-8",
        )
    except Exception:
        pass  # the index is a convenience; never break a chat turn for it


_SPRITE_CHATS_INDEX = "/work/chats/_index.jsonl"


async def _list_sprite_sessions() -> list[dict]:
    """List chat sessions stored inside the Sprite (survives browser state)."""
    settings = Settings.from_env()
    client = _sprites_client()
    try:
        await client.ensure_sprite(settings.sprite_name)
        result = await client.exec(
            settings.sprite_name, ["cat", _SPRITE_CHATS_INDEX], timeout=90
        )
        sessions: list[dict] = []
        for line in result.stdout.splitlines():
            try:
                entry = json.loads(line)
                if isinstance(entry, dict) and entry.get("id"):
                    sessions.append(entry)
            except json.JSONDecodeError:
                continue
        sessions.sort(key=lambda e: e.get("updated", ""), reverse=True)
        return sessions
    finally:
        await client.aclose()


async def _warm_sprite() -> dict:
    """Wake the Sprite and verify exec works; called by the UI on page load."""
    from .sprites import SpritesError

    settings = Settings.from_env()
    client = _sprites_client()
    try:
        info = await client.ensure_sprite(settings.sprite_name)
        result = await client.exec(settings.sprite_name, ["true"], timeout=90)
        out = {
            "ok": result.ok,
            "sprite": info.name,
            "status": info.status,
            "url": info.url or "",
        }
        # Best-effort: keep the MCP service registered so /mcp stays warm.
        # Skipped silently when REUSECODE_MCP_TOKEN is not configured.
        if settings.mcp_token:
            try:
                pushed = await _push_source(client, settings.sprite_name, settings.sprite_remote_dir)
                if pushed.ok:
                    out["mcp"] = await _ensure_sprite_mcp(client, settings)
            except Exception:
                pass
        return out
    except SpritesError:
        raise
    finally:
        await client.aclose()


_MCP_UPSTREAM_CACHE: dict = {"url": "", "at": 0.0}
_MCP_UPSTREAM_TTL = 300.0


async def _sprite_mcp_upstream() -> str:
    """Return the Sprite-hosted MCP endpoint URL (cached briefly).

    The Sprite URL is private (``sprite`` auth), so callers must also send
    ``Authorization: Bearer <sprite token>``; the MCP bearer token goes in
    ``X-ReuseCode-Token``.
    """
    from .sprites import SpritesError

    now = time.monotonic()
    if _MCP_UPSTREAM_CACHE["url"] and now - _MCP_UPSTREAM_CACHE["at"] < _MCP_UPSTREAM_TTL:
        return _MCP_UPSTREAM_CACHE["url"]

    settings = Settings.from_env()
    client = _sprites_client()
    try:
        info = await client.ensure_sprite(settings.sprite_name)
    finally:
        await client.aclose()
    base = (info.url or "").rstrip("/")
    if not base:
        raise SpritesError(f"Sprite {settings.sprite_name} has no URL; is the MCP service deployed?")
    upstream = f"{base}/mcp"
    _MCP_UPSTREAM_CACHE.update({"url": upstream, "at": now})
    return upstream


async def _proxy_mcp_request(method: str, path: str, body: bytes | None) -> tuple[int, str, bytes]:
    """Forward an MCP request to the Sprite service, injecting server-side tokens.

    Client -> Fly: ``Authorization: Bearer <REUSECODE_MCP_TOKEN>`` (checked by
    the caller). Fly -> Sprite: ``Authorization: Bearer <sprite token>`` for
    URL auth plus ``X-ReuseCode-Token: <REUSECODE_MCP_TOKEN>`` for the MCP
    middleware, so neither secret is exposed to the client.
    """
    import httpx

    from .sprites import resolve_sprite_token

    settings = Settings.from_env()
    upstream = await _sprite_mcp_upstream()
    if "?" in path:
        upstream += "?" + path.split("?", 1)[1]
    headers = {
        "Accept": "application/json, text/event-stream",
        "X-ReuseCode-Token": settings.mcp_token or "",
    }
    sprite_token = resolve_sprite_token()
    if sprite_token:
        headers["Authorization"] = f"Bearer {sprite_token}"
    if body is not None:
        headers["Content-Type"] = "application/json"
    async with httpx.AsyncClient(timeout=1800.0, follow_redirects=False) as client:
        resp = await client.request(method, upstream, content=body, headers=headers)
    return resp.status_code, resp.headers.get("content-type", "application/json"), resp.content


def _sprite_project_root(session_id: str) -> str:
    return f"/work/chats/{_session_slug(session_id)}/project/selected-foundation"


def _workspace_relative_path(raw_path: str) -> str:
    """Validate a browser path before resolving it inside the project root."""
    if not isinstance(raw_path, str) or not raw_path or len(raw_path) > 500:
        raise ValueError("file path is required")
    if raw_path.startswith(("/", "\\")) or "\\" in raw_path or "\x00" in raw_path:
        raise ValueError("file path must be relative to the project workspace")
    parts = raw_path.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("file path must be a normalized relative path")
    if any(
        part == ".git" or part in {".venv", "node_modules", ".reusecode-venv"}
        or part == ".env" or part.startswith(".env.")
        for part in parts
    ):
        raise ValueError("that workspace path is not available in the editor")
    return "/".join(parts)


async def _list_sprite_workspace(session_id: str) -> list[dict]:
    from .sprites import SpritesError

    settings = Settings.from_env()
    root = _sprite_project_root(session_id)
    script = """import json,os,sys
root=sys.argv[1]
out=[]
skip={'.git','.venv','node_modules','.reusecode-venv','__pycache__','.mypy_cache','.pytest_cache'}
if os.path.isdir(root):
  for current,dirs,files in os.walk(root,followlinks=False):
    rel=os.path.relpath(current,root)
    depth=0 if rel=='.' else rel.count(os.sep)+1
    dirs[:]=[d for d in dirs if d not in skip and d!='.env' and not d.startswith('.env.') and not os.path.islink(os.path.join(current,d))] if depth<7 else []
    if rel!='.': out.append({'path':rel.replace(os.sep,'/'),'type':'directory'})
    for name in files:
      path=os.path.join(current,name)
      relative=os.path.relpath(path,root)
      if name=='.env' or name.startswith('.env.') or os.path.islink(path): continue
      size=os.path.getsize(path)
      if size<=500000: out.append({'path':relative.replace(os.sep,'/'),'type':'file','size':size})
    if len(out)>=2500: break
print(json.dumps(out[:2500]))"""
    client = _sprites_client()
    try:
        result = await client.exec(settings.sprite_name, ["python3", "-c", script, root], timeout=60)
        if not result.ok:
            if "FileNotFoundError" in result.stderr:
                return []
            raise SpritesError(result.stderr[-1000:] or "Could not list Sprite workspace")
        parsed = json.loads(result.stdout or "[]")
        return parsed if isinstance(parsed, list) else []
    finally:
        await client.aclose()


async def _read_sprite_workspace_file(session_id: str, relative_path: str) -> str:
    path = _workspace_relative_path(relative_path)
    settings = Settings.from_env()
    root = _sprite_project_root(session_id)
    target = f"{root}/{path}"
    client = _sprites_client()
    try:
        check = await client.exec(
            settings.sprite_name,
            ["python3", "-c", "import pathlib,sys; r=pathlib.Path(sys.argv[1]).resolve(); "
             "p=pathlib.Path(sys.argv[2]).resolve(strict=True); "
             "assert p.is_relative_to(r) and p.is_file() and p.stat().st_size<=500000" , root, target],
            timeout=30,
        )
        if not check.ok:
            raise ValueError("file is missing, too large, or outside the project workspace")
        content = await client.read_file(settings.sprite_name, target, working_dir=root)
        return content.decode("utf-8", errors="replace")
    finally:
        await client.aclose()


async def _write_sprite_workspace_file(session_id: str, relative_path: str, content: str) -> None:
    from .sprites import SpritesError

    path = _workspace_relative_path(relative_path)
    if not isinstance(content, str) or len(content.encode("utf-8")) > 500_000:
        raise ValueError("file content exceeds the 500 KB editor limit")
    settings = Settings.from_env()
    root = _sprite_project_root(session_id)
    script = """import os,pathlib,sys,tempfile
root=pathlib.Path(sys.argv[1]).resolve()
target=root/sys.argv[2]
existing=target.parent
while not existing.exists() and existing!=root: existing=existing.parent
assert existing.resolve().is_relative_to(root)
target.parent.mkdir(parents=True,exist_ok=True)
assert target.parent.resolve().is_relative_to(root) and not target.is_symlink()
data=sys.stdin.buffer.read(500001)
assert len(data)<=500000
fd,tmp=tempfile.mkstemp(prefix='.reusecode-',dir=target.parent)
try:
  with os.fdopen(fd,'wb') as output: output.write(data)
  os.replace(tmp,target)
finally:
  if os.path.exists(tmp): os.unlink(tmp)"""
    client = _sprites_client()
    try:
        result = await client.exec(
            settings.sprite_name, ["python3", "-c", script, root, path],
            stdin=content.encode("utf-8"), timeout=60,
        )
        if not result.ok:
            raise SpritesError(result.stderr[-1000:] or "Could not save workspace file")
    finally:
        await client.aclose()


async def _sprite_session_lease(session_id: str, *, release: bool = False) -> dict:
    from .sprites import SpritesError

    settings = Settings.from_env()
    task_name = f"reusecode-{hashlib.sha256(_session_slug(session_id).encode()).hexdigest()[:24]}"
    if not re.fullmatch(r"[A-Za-z0-9_-]+", task_name):
        raise ValueError("invalid Sprite session")
    if release:
        argv = ["curl", "--fail", "--silent", "--show-error", "--unix-socket", "/.sprite/api.sock",
                "-X", "DELETE", f"http://sprite/v1/tasks/{task_name}"]
    else:
        argv = ["curl", "--fail", "--silent", "--show-error", "--unix-socket", "/.sprite/api.sock",
                "-X", "PUT", f"http://sprite/v1/tasks/{task_name}",
                "-H", "Content-Type: application/json", "-d", '{"expire":"5m"}']
    client = _sprites_client()
    try:
        result = await client.exec(settings.sprite_name, argv, timeout=60)
        if not result.ok:
            raise SpritesError(result.stderr[-1000:] or "Could not update Sprite session lease")
        return {"ok": True, "sprite": settings.sprite_name, "lease": "released" if release else "active"}
    finally:
        await client.aclose()


def _read_ws_frame(stream) -> tuple[int, bytes]:
    first = stream.read(2)
    if len(first) != 2:
        raise EOFError
    opcode = first[0] & 0x0F
    length = first[1] & 0x7F
    if length == 126:
        raw = stream.read(2)
        if len(raw) != 2:
            raise EOFError
        length = struct.unpack("!H", raw)[0]
    elif length == 127:
        raw = stream.read(8)
        if len(raw) != 8:
            raise EOFError
        length = struct.unpack("!Q", raw)[0]
    if length > 1_000_000:
        raise ValueError("terminal frame exceeds limit")
    mask = stream.read(4) if first[1] & 0x80 else b""
    payload = stream.read(length)
    if len(payload) != length:
        raise EOFError
    if mask:
        payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    return opcode, payload


def _ws_frame(opcode: int, payload: bytes) -> bytes:
    header = bytes([0x80 | opcode])
    length = len(payload)
    if length < 126:
        header += bytes([length])
    elif length < 65536:
        header += bytes([126]) + struct.pack("!H", length)
    else:
        header += bytes([127]) + struct.pack("!Q", length)
    return header + payload


def _cmd_agent_chat(_args: argparse.Namespace) -> int:
    """Run one LLM coding-agent turn inside a Sprite.

    Model access precedence:
    1. REUSECODE_LLM_API_KEY / NVIDIA_API_KEY / OPENAI_API_KEY, or
       REUSECODE_LLM_BASE_URL pointing at a connector gateway.
    2. Gemini Sprites Connector — REUSECODE_GEMINI_GATEWAY_URL, auto-discovery
       via /v1/gateway/list inside the Sprite, or GOOGLE_API_KEY fallback.
    """
    from .agent import ReuseCodeAgent, build_agent
    from .sprites import SpritesError

    request = json.loads(os.environ.get("REUSECODE_CHAT_REQUEST", "{}"))
    message = str(request.get("message", "")).strip()
    if not message:
        raise SpritesError("chat message is required")

    session_id = _session_slug(str(request.get("session_id") or ""))

    # Gemini connector fallback: only consulted when no OpenAI-compatible
    # endpoint/key is configured.
    provider = None
    gemini_model: str | None = None
    if not _llm_configured():
        gemini_gateway_url = os.environ.get("REUSECODE_GEMINI_GATEWAY_URL", "").strip()
        google_key = os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")

        if not gemini_gateway_url and not google_key:
            async def _discover_gemini() -> str:
                import httpx

                from .connectors.gateway import GATEWAY_LIST_URL, _extract_connector_gateway
                async with httpx.AsyncClient(timeout=15.0) as http:
                    try:
                        resp = await http.get(GATEWAY_LIST_URL, headers={"Accept": "application/json"})
                        if resp.status_code == 200:
                            payload = resp.json()
                            for name in ("gemini", "google", "google-gemini", "ai-gemini"):
                                url = _extract_connector_gateway(payload, name)
                                if url:
                                    return url
                    except Exception:
                        pass
                return ""
            gemini_gateway_url = asyncio.run(_discover_gemini())

        if gemini_gateway_url:
            import google.genai as genai
            from google.genai.types import HttpOptions
            from pydantic_ai.providers.google import GoogleProvider

            _genai_client = genai.Client(
                api_key="sprites-connector",
                http_options=HttpOptions(base_url=gemini_gateway_url + "/v1beta"),
            )
            provider = GoogleProvider(client=_genai_client)
        elif not google_key:
            raise SpritesError(
                "No model access configured. Add NVIDIA_API_KEY (or "
                "OPENAI_API_KEY / REUSECODE_LLM_API_KEY) or REUSECODE_LLM_BASE_URL "
                "as a Fly Machine secret, grant the Gemini Sprites Connector to "
                "this Sprite, or set GOOGLE_API_KEY."
            )
        # On the Gemini path the default model spec is NVIDIA-specific, so pin
        # a Gemini model unless the user explicitly configured a google: spec.
        _settings_now = Settings.from_env()
        _spec = (_settings_now.agent_model or "").strip() or _settings_now.model_name
        if not _spec.startswith("google:"):
            gemini_model = "google:gemini-2.0-flash"

    async def _run() -> dict:
        from pydantic_ai.exceptions import UnexpectedModelBehavior
        from pydantic_ai.messages import ModelMessagesTypeAdapter
        from pydantic_ai.usage import UsageLimits

        settings = Settings.from_env()
        deps = ReuseCodeAgent(settings)
        try:
            # History precedence: explicit client history wins; otherwise fall
            # back to the session's stored history inside the Sprite so chats
            # survive a cleared browser.
            history_raw = str(request.get("message_history") or "")
            if not history_raw:
                history_raw = deps.store.load_message_history(session_id) or ""
            history_raw = _trim_history_json(
                history_raw, settings.history_max_messages, settings.history_max_chars
            )
            history = (
                ModelMessagesTypeAdapter.validate_json(history_raw)
                if history_raw and history_raw != "[]"
                else None
            )
            workspace_ref_data = request.get("workspace_ref")
            workspace_kwarg: dict = {}
            if workspace_ref_data and isinstance(workspace_ref_data, dict):
                try:
                    from pydantic_ai.workspaces import WorkspaceRef

                    workspace_kwarg["workspace"] = WorkspaceRef(**workspace_ref_data)
                except Exception:
                    pass
            agent = build_agent(model=gemini_model, provider=provider)
            limits = UsageLimits(
                request_limit=settings.agent_request_limit or None,
                tool_calls_limit=settings.agent_tool_call_limit or None,
            )
            fallback_used = False
            try:
                result = await agent.run(
                    message,
                    deps=deps,
                    message_history=history,
                    usage_limits=limits,
                    **workspace_kwarg,
                )
            except UnexpectedModelBehavior:
                # The model kept emitting malformed tool calls after all
                # retries. Retry the turn once on the fallback model when one
                # is configured (the Gemini provider path has no fallback).
                fallback = (settings.agent_fallback_model or "").strip()
                if not fallback or provider is not None:
                    raise
                agent = build_agent(model=fallback)
                fallback_used = True
                result = await agent.run(
                    message,
                    deps=deps,
                    message_history=history,
                    usage_limits=limits,
                    **workspace_kwarg,
                )
            tool_calls: list[str] = []
            thinking_parts: list[str] = []
            for model_message in result.new_messages():
                for part in model_message.parts:
                    kind = getattr(part, "part_kind", "")
                    if kind == "tool-call":
                        name = getattr(part, "tool_name", "")
                        if name and name not in tool_calls:
                            tool_calls.append(name)
                    elif kind == "thinking":
                        text = getattr(part, "content", "") or ""
                        if text:
                            thinking_parts.append(text)
            thinking = "\n\n".join(thinking_parts)
            flow = _agent_flow(result.new_messages())
            response_text = str(result.output)
            if flow and flow[-1].get("type") == "llm_text" and flow[-1].get("text", "").strip() == response_text.strip():
                flow.pop()
            try:
                deps.store.save_chat_turn(session_id, "user", message)
                deps.store.save_chat_turn(session_id, "assistant", response_text)
                full_history = result.all_messages_json().decode("utf-8")
                deps.store.save_message_history(
                    session_id,
                    _trim_history_json(
                        full_history, settings.history_max_messages, settings.history_max_chars
                    ),
                )
                _update_session_index(session_id, message[:48])
            except Exception:
                pass  # transcript persistence must never break a chat turn
            workspace_ref = getattr(getattr(result, "workspace", None), "ref", None)
            model_used = (
                gemini_model
                or (settings.agent_fallback_model if fallback_used else "")
                or settings.agent_model
                or settings.model_name
            )
            response: dict = {
                "response": response_text,
                "message_history": result.all_messages_json().decode("utf-8"),
                "tool_calls": tool_calls,
                "model": model_used,
                "fallback_used": fallback_used,
                "thinking": thinking,
                "flow": flow,
            }
            if workspace_ref is not None:
                response["workspace_ref"] = {
                    "provider": getattr(workspace_ref, "provider", "sprites"),
                    "id": getattr(workspace_ref, "id", str(workspace_ref)),
                }
            return response
        finally:
            await deps.aclose()

    print(json.dumps(asyncio.run(_run())))
    return 0


def _cmd_code_agent(args: argparse.Namespace) -> int:
    """Run the pydantic-ai-harness coding agent against a Fly.io Sprite.

    Unlike ``agent-chat`` (which execs ``reusecode`` inside the Sprite), this
    agent runs on the controller: ``SpritesSandbox`` gives it a persistent
    Sprite workspace and ``Coder`` supplies file/shell tools natively.
    """
    from .code_agent import (
        DEFAULT_WORKING_DIR,
        build_coding_agent,
        close_research_agent,
        harness_available,
        history_from_json,
        history_to_json,
        load_deploy_state,
        load_workspace_ref,
        run_code_agent_turn,
        save_deploy_state,
        save_workspace_ref,
        sprite_info_for_ref,
        workspace_ref_of,
    )
    from .config import WorkspacePaths
    from .memory.store import MemoryStore

    if not harness_available():
        print(
            "[code-agent] pydantic-ai-harness is not installed. "
            "Install it with `pip install 'pydantic-ai-harness[sprites,coder]'`.",
            file=sys.stderr,
        )
        return 2
    if not _llm_configured():
        print(
            "[code-agent] REUSECODE_LLM_API_KEY (or NVIDIA_API_KEY / OPENAI_API_KEY) "
            "is required",
            file=sys.stderr,
        )
        return 2

    settings = _settings()
    paths = WorkspacePaths()
    store = MemoryStore(paths)
    session_id = "code-agent"

    agent_kwargs = {
        "working_dir": args.working_dir or DEFAULT_WORKING_DIR,
        "sprite_id": args.sprite,
        "sub_agents": not args.no_sub_agents,
    }
    if getattr(args, "desktop", False):
        agent_kwargs["computer_use"] = True
    if getattr(args, "capabilities", None) is not None:
        agent_kwargs["capabilities"] = args.capabilities
    if getattr(args, "no_research_tools", False):
        agent_kwargs["research_tools"] = False
    agent = build_coding_agent(settings, **agent_kwargs)
    workspace_ref = load_workspace_ref(paths)
    deploy_state = load_deploy_state(paths)
    history_raw = store.load_message_history(session_id) or ""
    history = history_from_json(history_raw)

    async def _turn(message: str):
        nonlocal agent, workspace_ref, history
        from pydantic_ai.exceptions import UnexpectedModelBehavior
        from pydantic_ai.usage import UsageLimits

        limits = UsageLimits(
            request_limit=settings.agent_request_limit or None,
            tool_calls_limit=settings.agent_tool_call_limit or None,
        )
        try:
            result = await run_code_agent_turn(
                agent,
                message,
                message_history=history or None,
                workspace_ref=workspace_ref,
                usage_limits=limits,
                deps=deploy_state,
            )
        except UnexpectedModelBehavior:
            # Malformed tool calls exhausted their retries: retry the turn
            # once on the fallback model, and keep using it for later turns.
            fallback = (settings.agent_fallback_model or "").strip()
            if not fallback:
                raise
            agent = build_coding_agent(settings, model=fallback, **agent_kwargs)
            result = await run_code_agent_turn(
                agent,
                message,
                message_history=history or None,
                workspace_ref=workspace_ref,
                usage_limits=limits,
                deps=deploy_state,
            )
        history = list(result.all_messages())
        new_ref = workspace_ref_of(result)
        if new_ref is not None:
            workspace_ref = new_ref
        return result

    def _persist(message: str, response: str) -> None:
        try:
            save_workspace_ref(paths, workspace_ref)
            save_deploy_state(paths, deploy_state)
            store.save_chat_turn(session_id, "user", message)
            store.save_chat_turn(session_id, "assistant", response)
            store.save_message_history(session_id, history_to_json(history))
        except Exception:
            pass  # persistence must never break an agent turn

    async def _report_sprite() -> None:
        """Print the workspace Sprite's auto-waking URL; optionally make it public."""
        info = await sprite_info_for_ref(workspace_ref)
        if not info:
            return
        url = info.get("url") or ""
        if args.public_url and info.get("name"):
            try:
                from .sprites import build_sprites_client

                client = build_sprites_client(settings)
                try:
                    await client.set_url_auth(info["name"], "public")
                finally:
                    await client.aclose()
                print("[sprite] URL auth set to public")
            except Exception as exc:
                print(f"[sprite] could not set URL auth to public: {exc}", file=sys.stderr)
        if url:
            print(f"[sprite] live URL (wakes on request, port 8080 services auto-start): {url}")

    async def _one_shot(message: str) -> dict:
        result = await _turn(message)
        response = str(result.output)
        _persist(message, response)
        if not args.json:
            await _report_sprite()
        payload = {
            "response": response,
            "message_history": history_to_json(history),
            "workspace": (
                {"provider": workspace_ref.provider, "id": workspace_ref.id}
                if workspace_ref is not None
                else None
            ),
        }
        if args.json:
            print(json.dumps(payload))
        else:
            print(response)
            if workspace_ref is not None:
                print(f"\n[Sprite: {workspace_ref.id} — resumes on next run]")
        return payload

    async def _interactive() -> int:
        print("ReuseCode coding agent (Sprite-backed). Type 'exit' to quit.\n")
        if workspace_ref is not None:
            print(f"[reattached workspace: {workspace_ref.id}]\n")
        while True:
            try:
                prompt = input("You > ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not prompt:
                continue
            if prompt.lower() in {"exit", "quit"}:
                break
            try:
                result = await _turn(prompt)
            except Exception as exc:
                print(f"\n[agent error] {exc}\n")
                continue
            response = str(result.output)
            _persist(prompt, response)
            print(f"\nAgent > {response}\n")
            if workspace_ref is not None:
                print(f"[Sprite: {workspace_ref.id}]\n")
        await _report_sprite()
        return 0

    if args.message:
        asyncio.run(_one_shot(args.message))
        asyncio.run(close_research_agent(deploy_state))
        return 0
    code = asyncio.run(_interactive())
    asyncio.run(close_research_agent(deploy_state))
    return code


def _make_handler(page: str):
    """Build the request handler that serves the page and JSON API.

    Kept separate from :func:`_serve_deterministic` so tests can drive it with
    an ephemeral server without blocking on ``serve_forever``.
    """
    from http.server import BaseHTTPRequestHandler

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _mcp_proxy(self, method: str) -> None:
            """Authenticated pass-through to the Sprite-hosted MCP endpoint."""
            settings = Settings.from_env()
            token = settings.mcp_token
            if not token:
                self._send(503, b'{"error":"MCP is not configured (REUSECODE_MCP_TOKEN unset)"}', "application/json")
                return
            auth = self.headers.get("Authorization", "")
            if not hmac.compare_digest(auth, f"Bearer {token}"):
                self._send(401, b'{"error":"bearer token required"}', "application/json")
                return
            try:
                length = int(self.headers.get("Content-Length", "0") or 0)
            except ValueError:
                length = 0
            if length > 5_000_000:
                self._send(413, b'{"error":"request too large"}', "application/json")
                return
            body = self.rfile.read(length) if length else None
            try:
                status, content_type, payload = asyncio.run(
                    _proxy_mcp_request(method, self.path, body)
                )
            except Exception as exc:
                self._send(502, json.dumps({"error": str(exc)}).encode(), "application/json")
                return
            self._send(status, payload, content_type.split(";", 1)[0] or "application/json")

        def _is_same_origin(self) -> bool:
            host = self.headers.get("Host", "")
            origin = self.headers.get("Origin", "")
            return bool(host) and origin in {f"https://{host}", f"http://{host}"}

        def _terminal_websocket(self) -> None:
            if not self._is_same_origin():
                self._send(401, b"same-origin browser connection required", "text/plain")
                return
            if self.headers.get("Upgrade", "").lower() != "websocket":
                self._send(426, b"websocket upgrade required", "text/plain")
                return
            key = self.headers.get("Sec-WebSocket-Key", "")
            if not key:
                self._send(400, b"websocket key required", "text/plain")
                return
            query = parse_qs(urlsplit(self.path).query)
            session_id = _session_slug((query.get("session_id") or [""])[0])
            terminal_id = (query.get("terminal_id") or [""])[0]
            try:
                rows = min(100, max(8, int((query.get("rows") or ["24"])[0])))
                cols = min(300, max(20, int((query.get("cols") or ["80"])[0])))
            except ValueError:
                rows, cols = 24, 80

            try:
                from sprites import SpritesClient as SDKSpritesClient

                settings = Settings.from_env()
                if not settings.sprite_token:
                    raise RuntimeError("Sprite API token is not configured")
                sdk_client = SDKSpritesClient(
                    token=settings.sprite_token,
                    base_url=settings.sprites_api_base,
                )
                sprite = sdk_client.sprite(settings.sprite_name)
            except Exception as exc:
                self._send(503, json.dumps({"error": f"Sprite terminal unavailable: {exc}"}).encode(), "application/json")
                return

            accept = base64.b64encode(
                hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
            ).decode("ascii")
            self.send_response(101, "Switching Protocols")
            self.send_header("Upgrade", "websocket")
            self.send_header("Connection", "Upgrade")
            self.send_header("Sec-WebSocket-Accept", accept)
            self.end_headers()
            self.wfile.flush()

            send_lock = threading.Lock()

            def send_frame(opcode: int, payload: bytes) -> None:
                with send_lock:
                    self.connection.sendall(_ws_frame(opcode, payload))

            class TerminalOutput:
                def write(self, data: bytes) -> int:
                    if data:
                        send_frame(2, data)
                    return len(data)

                def flush(self) -> None:
                    return None

            root = _sprite_project_root(session_id)
            try:
                active_sessions = {item.id for item in sprite.list_sessions()}
                if terminal_id and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", terminal_id) and terminal_id in active_sessions:
                    command = sprite.attach_session(terminal_id)
                else:
                    sprite.run("mkdir", "-p", root, timeout=30)
                    command = sprite.command("bash", "-l", cwd=root, tty=True, tty_rows=rows, tty_cols=cols)
                command.stdout = TerminalOutput()
                command.stderr = command.stdout
            except Exception as exc:
                send_frame(1, json.dumps({"type": "terminal_error", "message": str(exc)}).encode())
                send_frame(8, struct.pack("!H", 1011))
                sdk_client.close()
                return

            def forward_terminal_info(raw: bytes) -> None:
                try:
                    info = json.loads(raw.decode("utf-8"))
                    session_value = info.get("session_id") or info.get("id")
                    if info.get("type") == "session_info" and session_value:
                        send_frame(1, json.dumps({"type": "session_info", "id": str(session_value)}).encode())
                except (UnicodeDecodeError, json.JSONDecodeError, OSError):
                    pass

            async def relay_terminal() -> None:
                from sprites.websocket import WSCommand

                remote = WSCommand(command)
                remote.text_message_handler = forward_terminal_info
                frame_task = None
                try:
                    await remote.start()
                    frame_task = asyncio.create_task(asyncio.to_thread(_read_ws_frame, self.rfile))
                    remote_task = remote._io_task
                    while remote_task is not None and not remote_task.done():
                        done, _ = await asyncio.wait(
                            {frame_task, remote_task}, return_when=asyncio.FIRST_COMPLETED
                        )
                        if remote_task in done:
                            break
                        opcode, payload = frame_task.result()
                        if opcode == 8:
                            break
                        if opcode == 9:
                            send_frame(10, payload)
                        elif opcode in {1, 2}:
                            control = None
                            if opcode == 1:
                                try:
                                    control = json.loads(payload.decode("utf-8"))
                                except (UnicodeDecodeError, json.JSONDecodeError):
                                    pass
                            if isinstance(control, dict) and control.get("type") == "resize":
                                new_cols = min(300, max(20, int(control.get("cols", cols))))
                                new_rows = min(100, max(8, int(control.get("rows", rows))))
                                await remote.resize(new_cols, new_rows)
                            elif remote.ws is not None:
                                await remote.ws.send(payload)
                        frame_task = asyncio.create_task(asyncio.to_thread(_read_ws_frame, self.rfile))
                except (EOFError, OSError, ValueError, RuntimeError) as exc:
                    if not isinstance(exc, (EOFError, OSError)):
                        try:
                            send_frame(1, json.dumps({"type": "terminal_error", "message": str(exc)}).encode())
                        except OSError:
                            pass
                finally:
                    try:
                        self.connection.shutdown(socket.SHUT_RD)
                    except OSError:
                        pass
                    if frame_task is not None and not frame_task.done():
                        frame_task.cancel()
                        await asyncio.gather(frame_task, return_exceptions=True)
                    await remote.close()
                    try:
                        exit_code = await remote.wait()
                    except Exception:
                        exit_code = -1
                    try:
                        send_frame(1, json.dumps({"type": "terminal_exit", "code": exit_code}).encode())
                        send_frame(8, struct.pack("!H", 1000))
                    except OSError:
                        pass
                    sdk_client.close()

            asyncio.run(relay_terminal())

        def do_GET(self) -> None:  # noqa: N802
            # Strip any query string so /?  and / both serve the page.
            path = self.path.split("?", 1)[0]
            if path in {"/", "/index.html"}:
                self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
            elif path == "/api/terminal":
                self._terminal_websocket()
            elif path == "/api/workspace/files":
                query = parse_qs(urlsplit(self.path).query)
                session_id = (query.get("session_id") or [""])[0]
                try:
                    result = asyncio.run(_list_sprite_workspace(session_id))
                    self._send(200, json.dumps({"files": result}).encode(), "application/json; charset=utf-8")
                except Exception as exc:
                    self._send(502, json.dumps({"error": str(exc)}).encode(), "application/json; charset=utf-8")
            elif path == "/api/workspace/read":
                query = parse_qs(urlsplit(self.path).query)
                session_id = (query.get("session_id") or [""])[0]
                relative_path = (query.get("path") or [""])[0]
                try:
                    content = asyncio.run(_read_sprite_workspace_file(session_id, relative_path))
                    self._send(200, json.dumps({"path": relative_path, "content": content}).encode(), "application/json; charset=utf-8")
                except ValueError as exc:
                    self._send(400, json.dumps({"error": str(exc)}).encode(), "application/json; charset=utf-8")
                except Exception as exc:
                    self._send(404, json.dumps({"error": str(exc)}).encode(), "application/json; charset=utf-8")
            elif path.startswith("/assets/"):
                asset_name = path.removeprefix("/assets/")
                asset_path = Path(__file__).resolve().parent / "static" / asset_name
                static_root = (Path(__file__).resolve().parent / "static").resolve()
                try:
                    resolved = asset_path.resolve(strict=True)
                    if not resolved.is_relative_to(static_root) or not resolved.is_file():
                        raise FileNotFoundError
                    content_type = mimetypes.guess_type(resolved.name)[0] or "application/octet-stream"
                    self._send(200, resolved.read_bytes(), content_type)
                except (OSError, RuntimeError):
                    self._send(404, b"not found", "text/plain; charset=utf-8")
            elif path == "/healthz":
                self._send(200, b'{"status":"ok"}', "application/json")
            elif path == "/api/sessions":
                try:
                    body = json.dumps({"sessions": asyncio.run(_list_sprite_sessions())}).encode("utf-8")
                    self._send(200, body, "application/json; charset=utf-8")
                except Exception as exc:
                    body = json.dumps({"sessions": [], "error": str(exc)}).encode("utf-8")
                    self._send(502, body, "application/json; charset=utf-8")
            elif path == "/api/warmup":
                # Fire-and-forget from the chat UI: wakes the Sprite and runs a
                # trivial exec so the first real message doesn't pay cold-start.
                try:
                    body = json.dumps(asyncio.run(_warm_sprite())).encode("utf-8")
                    self._send(200, body, "application/json; charset=utf-8")
                except Exception as exc:
                    body = json.dumps({"ok": False, "error": str(exc)}).encode("utf-8")
                    self._send(502, body, "application/json; charset=utf-8")
            elif path == "/mcp" or path.startswith("/mcp/"):
                self._mcp_proxy("GET")
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self) -> None:  # noqa: N802
            post_path = self.path.split("?", 1)[0]
            if post_path == "/mcp" or post_path.startswith("/mcp/"):
                self._mcp_proxy("POST")
                return
            browser_paths = {
                "/api/chat", "/api/workspace/write", "/api/session/heartbeat", "/api/session/end"
            }
            if self.path not in browser_paths | {"/api/run"}:
                self._send(404, b"not found", "text/plain")
                return

            # Fly.io's proxy strips Sec-Fetch-* headers, so we cannot rely on
            # Sec-Fetch-Site for same-origin enforcement. Matching Origin against
            # Host is sufficient: the browser always sends Origin on cross-origin
            # POST requests, and same-origin fetches match the page's host.
            # /api/run is unauthenticated (deterministic pipeline, no secrets).
            if self.path in browser_paths and not self._is_same_origin():
                self._send(401, b'{"error":"same-origin browser request required"}', "application/json")
                return

            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send(400, b'{"error":"invalid Content-Length"}', "application/json")
                return
            if length < 1 or length > 1_000_000:
                self._send(413 if length > 1_000_000 else 400, b'{"error":"request body must be 1-1000000 bytes"}', "application/json")
                return
            try:
                payload = json.loads(self.rfile.read(length))
            except (json.JSONDecodeError, UnicodeDecodeError):
                self._send(400, b'{"error":"request body must be valid JSON"}', "application/json")
                return
            if not isinstance(payload, dict):
                self._send(400, b'{"error":"request body must be a JSON object"}', "application/json")
                return

            if self.path in {"/api/session/heartbeat", "/api/session/end"}:
                session_id = payload.get("session_id", "")
                if not isinstance(session_id, str) or not session_id or len(session_id) > 200:
                    self._send(400, b'{"error":"valid session_id is required"}', "application/json")
                    return
                try:
                    result = asyncio.run(
                        _sprite_session_lease(session_id, release=self.path == "/api/session/end")
                    )
                    self._send(200, json.dumps(result).encode(), "application/json; charset=utf-8")
                except Exception as exc:
                    self._send(502, json.dumps({"error": str(exc)}).encode(), "application/json; charset=utf-8")
                return

            if self.path == "/api/workspace/write":
                session_id = payload.get("session_id", "")
                relative_path = payload.get("path", "")
                content = payload.get("content", "")
                if not isinstance(session_id, str) or not session_id or len(session_id) > 200:
                    self._send(400, b'{"error":"valid session_id is required"}', "application/json")
                    return
                try:
                    awaitable = _write_sprite_workspace_file(session_id, relative_path, content)
                    asyncio.run(awaitable)
                    self._send(200, json.dumps({"ok": True, "path": relative_path}).encode(), "application/json; charset=utf-8")
                except (ValueError, TypeError) as exc:
                    self._send(400, json.dumps({"error": str(exc)}).encode(), "application/json; charset=utf-8")
                except Exception as exc:
                    self._send(502, json.dumps({"error": str(exc)}).encode(), "application/json; charset=utf-8")
                return

            message = str(payload.get("message", payload.get("idea", ""))).strip()
            if not message:
                self._send(400, b'{"error":"message is required"}', "application/json")
                return

            if self.path == "/api/run":
                idea = message
                implement = payload.get("implement", False)
                if not isinstance(implement, bool):
                    self._send(400, b'{"error":"implement must be a boolean"}', "application/json")
                    return
                try:
                    report = asyncio.run(_run_sprite_pipeline(idea, implement=implement))
                    body = json.dumps(
                        {"report": report.model_dump(mode="json"), "execution": {"backend": "sprite"}}
                    ).encode("utf-8")
                    self._send(200, body, "application/json; charset=utf-8")
                except Exception as exc:
                    from .sprites import SpritesError

                    status = 502 if isinstance(exc, SpritesError) else 500
                    body = json.dumps({"error": str(exc)}).encode("utf-8")
                    self._send(status, body, "application/json; charset=utf-8")
                return

            history = payload.get("message_history", "")
            if not isinstance(history, str) or len(history) > 900_000:
                self._send(400, b'{"error":"message_history must be a string under 900000 characters"}', "application/json")
                return
            session_id = payload.get("session_id", "")
            if not isinstance(session_id, str) or len(session_id) > 200:
                self._send(400, b'{"error":"session_id must be a string under 200 characters"}', "application/json")
                return
            session_id = _session_slug(session_id)
            workspace_ref = payload.get("workspace_ref")
            if workspace_ref is not None and not isinstance(workspace_ref, dict):
                self._send(400, b'{"error":"workspace_ref must be an object"}', "application/json")
                return

            # The browser chat is a real multi-turn coding agent. The model and
            # all coding tools run inside the Sprite; Fly keeps the API key in
            # its machine secret store and forwards it only for this invocation.
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()

            def _sse(payload: dict) -> None:
                try:
                    self.wfile.write(f"data: {json.dumps(payload)}\n\n".encode())
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def emit(stage: str, message: str) -> None:
                _sse({"stage": stage, "message": message})

            try:
                emit("sprite", "Starting the coding agent inside your Sprite")
                from threading import Event, Thread

                heartbeat_stop = Event()

                def heartbeat() -> None:
                    while not heartbeat_stop.wait(15):
                        _sse({"stage": "heartbeat"})

                heartbeat_thread = Thread(target=heartbeat, daemon=True)
                heartbeat_thread.start()
                try:
                    with _chat_lock(session_id):
                        result = asyncio.run(
                            _run_sprite_agent(message, history, session_id, workspace_ref)
                        )
                finally:
                    heartbeat_stop.set()
                    heartbeat_thread.join(timeout=1)
                for tool in result.get("tool_calls", []):
                    emit("tool", tool)
                _sse({"stage": "done", **result})
            except Exception as exc:  # surface pipeline failures to the UI
                _sse({"stage": "error", "message": str(exc)})

        def do_DELETE(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path == "/mcp" or path.startswith("/mcp/"):
                self._mcp_proxy("DELETE")
            else:
                self._send(404, b"not found", "text/plain")

        def log_message(self, *args: object) -> None:  # keep the console quiet
            return

    return Handler


def _serve_deterministic(host: str, port: int) -> int:
    """Serve the browser chat and authenticated JSON API over the pipeline."""
    from http.server import ThreadingHTTPServer

    index_path = Path(__file__).resolve().parent / "static" / "index.html"
    page = index_path.read_text(encoding="utf-8") if index_path.is_file() else _CHAT_PAGE
    server = ThreadingHTTPServer((host, port), _make_handler(page))
    print(f"ReuseCode web service running at http://{host}:{port} (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def _cmd_mcp(args: argparse.Namespace) -> int:
    """Serve the ReuseCode pipeline over MCP (typically inside a Sprite)."""
    from .mcp_server import run_server

    run_server(
        transport=args.transport,
        host=args.host,
        port=args.port,
        offline=args.offline,
    )
    return 0


def _cmd_web(args: argparse.Namespace) -> int:
    engine = args.engine
    if engine in {"auto", "pydantic-ai"}:
        try:
            import uvicorn  # noqa: F401

            from .agent import build_agent, build_sprite_agent

            settings = _settings()
            if settings.sprite_token:
                # Harness path: the agent runs here (the controller) while
                # Coder's shell/file tools run in a Fly.io Sprite supplied by
                # SpritesSandbox (see pydantic-ai harness docs).
                agent = build_sprite_agent(settings=settings)
            else:
                agent = build_agent(settings=settings)
            app = agent.to_web()
        except Exception as exc:  # pragma: no cover - depends on optional deps
            if engine == "pydantic-ai":
                print(f"Could not start the Pydantic AI web UI: {exc}", file=sys.stderr)
                return 1
            print(f"[info] Pydantic AI web UI unavailable ({exc}); using the built-in chat interface.")
        else:

            print(f"ReuseCode (Pydantic AI web UI) running at http://{args.host}:{args.port}")
            uvicorn.run(app, host=args.host, port=args.port, log_level="info")
            return 0
    return _serve_deterministic(args.host, args.port)


# ---------------------------------------------------------------------------
# Fly.io Sprites control-plane commands
# ---------------------------------------------------------------------------
def _sprites_client():
    from .sprites import SpritesError, build_sprites_client

    client = build_sprites_client()
    if not client._token:
        raise SpritesError(
            "No Sprites token configured. Set SPRITE_TOKEN (or SPRITES_TOKEN / "
            "SPRITES_API_TOKEN / SPRITE_API_TOKEN) - create one at https://sprites.dev/account."
        )
    return client


def _project_root() -> Path:
    """The ReuseCode source tree (parent of the installed package dir)."""
    return Path(__file__).resolve().parent.parent


def _cmd_sprite_ensure(args: argparse.Namespace) -> int:
    client = _sprites_client()

    async def _ensure():
        try:
            return await client.ensure_sprite(args.name or _settings().sprite_name, public_url=args.public)
        finally:
            await client.aclose()

    info = asyncio.run(_ensure())
    print(json.dumps(info.model_dump(), indent=2))
    return 0


def _cmd_sprite_push(args: argparse.Namespace) -> int:
    client = _sprites_client()
    settings = _settings()
    name = args.name or settings.sprite_name
    local = Path(args.path) if args.path else _project_root()
    remote = args.remote or settings.sprite_remote_dir

    async def _push():
        try:
            return await client.push_directory(name, local, remote)
        finally:
            await client.aclose()

    result = asyncio.run(_push())
    print(result.stdout or result.raw or "(no output)")
    if not result.ok:
        print(f"push failed: {result.stderr or result.raw[:400]}", file=sys.stderr)
        return 1
    return 0


def _cmd_sprite_exec(args: argparse.Namespace) -> int:
    command = list(args.command)
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        print("usage: reusecode sprite exec -- <command> [args...]", file=sys.stderr)
        return 2
    client = _sprites_client()
    settings = _settings()
    name = args.name or settings.sprite_name

    async def _exec():
        try:
            return await client.exec(
                name, command, cwd=args.cwd, env=_parse_env(args.env), timeout=args.timeout
            )
        finally:
            await client.aclose()

    result = asyncio.run(_exec())
    sys.stdout.write(result.stdout)
    sys.stderr.write(result.stderr)
    if result.timed_out:
        print(f"\n[exec] timed out after {result.duration_seconds}s", file=sys.stderr)
    return 0 if result.ok else (result.returncode or 1)


def _cmd_sprite_gateway(args: argparse.Namespace) -> int:
    """List the connectors configured for the organization (controller side)."""
    import httpx

    from .sprites import CONNECTOR_LIST_URL, resolve_sprite_token

    token = resolve_sprite_token()
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    with httpx.Client(timeout=20.0, headers=headers) as http:
        resp = http.get(CONNECTOR_LIST_URL)
    print(resp.text[:8000])
    return 0 if resp.status_code == 200 else 1


def _sprite_checkpoint_client(args: argparse.Namespace):
    """Shared setup for checkpoint subcommands."""
    from .sprites import build_sprites_client

    settings = _settings()
    name = getattr(args, "name", None) or settings.sprite_name
    client = build_sprites_client(settings)
    return client, name


def _cmd_sprite_checkpoint_create(args: argparse.Namespace) -> int:
    from .sprites import SpritesError

    async def _run() -> int:
        client, name = _sprite_checkpoint_client(args)
        try:
            checkpoint_id = await client.create_checkpoint(name, args.comment)
            print(checkpoint_id or "(no checkpoint id returned)")
            return 0 if checkpoint_id else 1
        except SpritesError as exc:
            print(f"[sprite] checkpoint failed: {exc}", file=sys.stderr)
            return 1
        finally:
            await client.aclose()

    return asyncio.run(_run())


def _cmd_sprite_checkpoint_list(args: argparse.Namespace) -> int:
    from .sprites import SpritesError

    async def _run() -> int:
        client, name = _sprite_checkpoint_client(args)
        try:
            for ckpt in await client.list_checkpoints(name):
                comment = f"  # {ckpt.comment}" if ckpt.comment else ""
                print(f"{ckpt.id}  {ckpt.create_time}{comment}")
            return 0
        except SpritesError as exc:
            print(f"[sprite] list failed: {exc}", file=sys.stderr)
            return 1
        finally:
            await client.aclose()

    return asyncio.run(_run())


def _cmd_sprite_checkpoint_restore(args: argparse.Namespace) -> int:
    from .sprites import SpritesError

    async def _run() -> int:
        client, name = _sprite_checkpoint_client(args)
        try:
            checkpoint_id = args.checkpoint_id
            if checkpoint_id == "latest":
                checkpoints = await client.list_checkpoints(name)
                if not checkpoints:
                    print("[sprite] no checkpoints found", file=sys.stderr)
                    return 1
                checkpoint_id = max(checkpoints, key=lambda c: c.create_time).id
            if not args.yes:
                confirm = input(
                    f"Restore sprite '{name}' to checkpoint {checkpoint_id}? "
                    "This rewinds the entire filesystem. [y/N] "
                )
                if confirm.strip().lower() not in {"y", "yes"}:
                    print("aborted")
                    return 1
            await client.restore_checkpoint(name, checkpoint_id)
            print(f"restored {name} to {checkpoint_id}")
            return 0
        except SpritesError as exc:
            print(f"[sprite] restore failed: {exc}", file=sys.stderr)
            return 1
        finally:
            await client.aclose()

    return asyncio.run(_run())


def _cmd_sprite_run(args: argparse.Namespace) -> int:
    """Deploy ReuseCode into the Sprite and run the pipeline there.

    This is the hackathon path: the agent executes *inside* the Sprite, so the
    GitHub connector gateway authenticates it and all workspace state persists.
    """
    from .sprites import SpritesError

    settings = _settings()
    client = _sprites_client()
    name = args.name or settings.sprite_name
    remote = args.remote or settings.sprite_remote_dir

    async def _run() -> int:
        try:
            info = await client.ensure_sprite(name, public_url=args.public)
            print(f"[sprite] {info.name} status={info.status} url={info.url or '-'}")

            local = Path(args.path) if args.path else _project_root()
            print(f"[sprite] pushing {local} -> {name}:{remote}")
            push = await client.push_directory(name, local, remote)
            if not push.ok:
                print(f"[sprite] push failed: {push.stderr or push.raw[:400]}", file=sys.stderr)
                return 1

            checkpoint_id = None
            if settings.sprite_checkpoint:
                try:
                    checkpoint_id = await client.create_checkpoint(
                        name, f"pre-sprite-run: {args.idea[:60]}"
                    )
                except SpritesError:
                    checkpoint_id = None
                if checkpoint_id:
                    print(f"[sprite] checkpoint {checkpoint_id} (restore: reusecode sprite checkpoint restore {checkpoint_id} --yes)")

            idea_env = {"REUSECODE_IDEA": args.idea, "REUSECODE_ROOT": "/work"}
            script = (
                _sprite_bootstrap(remote)
                + '.venv/bin/reusecode run "$REUSECODE_IDEA"'
            )
            print("[sprite] bootstrapping and running the pipeline (this can take a few minutes)...")
            result = await client.exec(name, ["bash", "-c", script], env=idea_env, timeout=args.timeout)
            sys.stdout.write(result.stdout)
            sys.stderr.write(result.stderr)
            if result.timed_out:
                print(f"\n[sprite] run timed out after {result.duration_seconds}s", file=sys.stderr)
            return 0 if result.ok else (result.returncode or 1)
        except SpritesError as exc:
            print(f"[sprite] error: {exc}", file=sys.stderr)
            return 1
        finally:
            await client.aclose()

    return asyncio.run(_run())


def _cmd_sprite_mcp(args: argparse.Namespace) -> int:
    """Deploy the ReuseCode MCP server into the Sprite as a persistent service.

    Registers ``reusecode-mcp`` via the Sprites services API so the endpoint
    is restarted whenever the Sprite wakes, keeps the Sprite URL private
    (``sprite`` auth), and prints the public ``/mcp`` path on the Fly app.
    """
    from .sprites import SpritesError

    settings = _settings()
    client = _sprites_client()
    name = args.name or settings.sprite_name
    remote = args.remote or settings.sprite_remote_dir

    async def _deploy() -> int:
        try:
            info = await client.ensure_sprite(name)
            print(f"[sprite] {info.name} status={info.status} url={info.url or '-'}")
            pushed = await _push_source(client, name, remote)
            if not pushed.ok:
                raise SpritesError(f"could not sync ReuseCode to Sprite {name}: {pushed.stderr or pushed.raw}")
            result = await _ensure_sprite_mcp(client, settings, remote)
            print(json.dumps(result, indent=2))
            if not result.get("enabled"):
                print(
                    "[sprite] MCP disabled: set REUSECODE_MCP_TOKEN (Fly secret) and re-run.",
                    file=sys.stderr,
                )
                return 1
            return 0
        except SpritesError as exc:
            print(f"[sprite] error: {exc}", file=sys.stderr)
            return 1
        finally:
            await client.aclose()

    return asyncio.run(_deploy())


def _cmd_sprite_destroy(args: argparse.Namespace) -> int:
    """Delete the Sprite so it stops billing.

    Sprites have no lifetime limit: an idle Sprite sleeps but keeps its files
    and packages, and is billed for storage until it is deleted. Deleting is
    safe to re-run - destroying a Sprite that does not exist is a no-op.
    """
    settings = _settings()
    client = _sprites_client()
    name = args.name or settings.sprite_name

    async def _destroy():
        try:
            await client.delete_sprite(name)
        finally:
            await client.aclose()

    asyncio.run(_destroy())
    print(f"[sprite] destroyed {name}")
    return 0


def _settings():
    from .config import Settings

    return Settings.from_env()


def _parse_env(pairs: list[str] | None) -> dict[str, str]:
    env: dict[str, str] = {}
    for pair in pairs or []:
        if "=" in pair:
            key, value = pair.split("=", 1)
            env[key] = value
    return env


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="reusecode", description="Reuse-first software engineering agent.")
    sub = parser.add_subparsers(dest="command", required=True)

    verify = sub.add_parser("verify", help="probe the Sprites GitHub Connector")
    verify.add_argument("--offline", action="store_true", help="use bundled fixtures")
    verify.set_defaults(func=_cmd_verify)

    run = sub.add_parser("run", help="run the full pipeline for an idea")
    run.add_argument("idea", help="natural-language description of the software idea")
    run.add_argument("--no-implement", action="store_true", help="stop after the reuse plan")
    run.add_argument("--offline", action="store_true", help="use bundled fixtures instead of GitHub")
    run.add_argument("--root", default=None, help="workspace root (default: /work)")
    run.add_argument("--json", action="store_true", help="emit the full report as JSON")
    run.set_defaults(func=_cmd_run)

    experiment = sub.add_parser("experiment", help="run the from-scratch vs ReuseCode baseline comparison")
    experiment.add_argument("--offline", action="store_true", help="use bundled fixtures instead of GitHub")
    experiment.add_argument("--root", default=None, help="workspace root (default: /work)")
    experiment.add_argument("--json", action="store_true", help="emit the raw experiment results as JSON")
    experiment.set_defaults(func=_cmd_experiment)

    mcp_cmd = sub.add_parser(
        "mcp",
        help="serve the ReuseCode pipeline as an MCP server (run inside a Sprite)",
    )
    mcp_cmd.add_argument("--transport", choices=["http", "stdio"], default="http")
    mcp_cmd.add_argument("--host", default="127.0.0.1")
    mcp_cmd.add_argument("--port", type=int, default=8080)
    mcp_cmd.add_argument("--offline", action="store_true", help="use bundled fixtures instead of live connectors")
    mcp_cmd.set_defaults(func=_cmd_mcp)

    web = sub.add_parser("web", help="start the idea intake web chat")
    web.add_argument("--host", default="0.0.0.0")
    web.add_argument("--port", type=int, default=8090)
    web.add_argument("--engine", choices=["auto", "pydantic-ai", "builtin"], default="auto")
    web.add_argument("--offline", action="store_true")
    web.set_defaults(func=_cmd_web)

    agent_chat = sub.add_parser("agent-chat", help="run an LLM coding-agent turn inside a Sprite")
    agent_chat.set_defaults(func=_cmd_agent_chat)

    code_agent = sub.add_parser(
        "code-agent",
        help="interactive coding agent: pydantic-ai-harness + SpritesSandbox (needs 'harness' extra)",
    )
    code_agent.add_argument("--message", default=None, help="run a single turn and exit")
    code_agent.add_argument("--sprite", default=None, help="pin the Sprite name (default: pydantic-ai-*)")
    code_agent.add_argument("--working-dir", default=None, help="project dir inside the Sprite (default: /home/sprite/project)")
    code_agent.add_argument("--no-sub-agents", action="store_true", help="disable Coder() sub-agents")
    code_agent.add_argument(
        "--desktop", action="store_true",
        help="give the Sprite a desktop and enable the ComputerUse capability (REUSECODE_COMPUTER_USE=1)",
    )
    code_agent.add_argument(
        "--capabilities", default=None,
        help=(
            "comma-separated harness capabilities to enable "
            "(current_time,detect_loops,report_tool_errors,tool_output_limits,planning); "
            "'none' disables all (REUSECODE_AGENT_CAPABILITIES)"
        ),
    )
    code_agent.add_argument(
        "--no-research-tools", action="store_true",
        help="disable the ReuseCode research tools on the coding agent",
    )
    code_agent.add_argument("--public-url", action="store_true", help="make the Sprite URL publicly accessible (no auth)")
    code_agent.add_argument("--json", action="store_true", help="emit the turn result as JSON")
    code_agent.set_defaults(func=_cmd_code_agent)

    sprite = sub.add_parser("sprite", help="manage the Fly.io Sprite ReuseCode runs in")
    sprite_sub = sprite.add_subparsers(dest="sprite_command", required=True)

    ensure = sprite_sub.add_parser("ensure", help="create the Sprite if needed and print its info")
    ensure.add_argument("--name", default=None, help="sprite name (default: REUSECODE_SPRITE_NAME or 'reusecode')")
    ensure.add_argument("--public", action="store_true", help="make the sprite URL publicly accessible")
    ensure.set_defaults(func=_cmd_sprite_ensure)

    push = sprite_sub.add_parser("push", help="push the local source tree into the Sprite")
    push.add_argument("--name", default=None)
    push.add_argument("--path", default=None, help="local directory to push (default: repo root)")
    push.add_argument("--remote", default=None, help="remote dir (default: /work/reusecode)")
    push.set_defaults(func=_cmd_sprite_push)

    destroy = sprite_sub.add_parser("destroy", help="delete the Sprite (stops billing; safe to re-run)")
    destroy.add_argument("--name", default=None, help="sprite name (default: REUSECODE_SPRITE_NAME or 'reusecode')")
    destroy.set_defaults(func=_cmd_sprite_destroy)

    execp = sprite_sub.add_parser("exec", help="run a command inside the Sprite")
    execp.add_argument("command", nargs=argparse.REMAINDER, help="command and args, e.g. -- ls -la /work")
    execp.add_argument("--name", default=None)
    execp.add_argument("--cwd", default=None)
    execp.add_argument("--env", action="append", default=[], help="KEY=VALUE, repeatable")
    execp.add_argument("--timeout", type=float, default=300.0)
    execp.set_defaults(func=_cmd_sprite_exec)

    mcp_svc = sprite_sub.add_parser(
        "mcp", help="deploy the ReuseCode MCP server into the Sprite as a persistent service"
    )
    mcp_svc.add_argument("--name", default=None)
    mcp_svc.add_argument("--remote", default=None, help="remote dir (default: /work/reusecode)")
    mcp_svc.set_defaults(func=_cmd_sprite_mcp)

    gateway = sprite_sub.add_parser("gateway", help="list connectors granted to Sprites")
    gateway.set_defaults(func=_cmd_sprite_gateway)

    checkpoint_sub = sprite_sub.add_parser(
        "checkpoint", help="snapshot / restore the Sprite filesystem"
    )
    checkpoint_commands = checkpoint_sub.add_subparsers(dest="checkpoint_command", required=True)

    ckpt_create = checkpoint_commands.add_parser("create", help="create a filesystem checkpoint")
    ckpt_create.add_argument("--name", default=None)
    ckpt_create.add_argument("--comment", default="", help="checkpoint comment")
    ckpt_create.set_defaults(func=_cmd_sprite_checkpoint_create)

    ckpt_list = checkpoint_commands.add_parser("list", help="list checkpoints")
    ckpt_list.add_argument("--name", default=None)
    ckpt_list.set_defaults(func=_cmd_sprite_checkpoint_list)

    ckpt_restore = checkpoint_commands.add_parser(
        "restore", help="roll the filesystem back to a checkpoint (destructive)"
    )
    ckpt_restore.add_argument("checkpoint_id", help="checkpoint id (or 'latest')")
    ckpt_restore.add_argument("--name", default=None)
    ckpt_restore.add_argument("--yes", action="store_true", help="skip confirmation")
    ckpt_restore.set_defaults(func=_cmd_sprite_checkpoint_restore)

    srun = sprite_sub.add_parser("run", help="deploy ReuseCode into the Sprite and run an idea there")
    srun.add_argument("idea", help="natural-language description of the software idea")
    srun.add_argument("--name", default=None)
    srun.add_argument("--path", default=None, help="local source dir to push (default: repo root)")
    srun.add_argument("--remote", default=None, help="remote dir (default: /work/reusecode)")
    srun.add_argument("--public", action="store_true", help="make the sprite URL publicly accessible")
    srun.add_argument("--timeout", type=float, default=1800.0, help="max seconds for the remote run")
    srun.set_defaults(func=_cmd_sprite_run)
    return parser


def cli(argv: list[str] | None = None) -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    parser = build_parser()
    args = parser.parse_args(argv)
    _configure_env(args)
    try:
        return int(args.func(args))
    except Exception as exc:
        # Surface Sprites/connector failures cleanly instead of a traceback.
        from .connectors.github import ConnectorError
        from .sprites import SpritesError

        if isinstance(exc, (SpritesError, ConnectorError)):
            print(f"error: {exc}", file=sys.stderr)
            return 1
        raise


def main() -> int:  # pragma: no cover - thin wrapper
    return cli()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
