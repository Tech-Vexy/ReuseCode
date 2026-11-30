"""Command line and web entrypoints.

    reusecode verify                      # probe the Sprites GitHub Connector
    reusecode run "an idea" [--offline]   # run the full pipeline
    reusecode experiment [--offline]      # from-scratch vs ReuseCode baseline
    reusecode web [--engine auto]         # idea intake web chat
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shlex
import sys
from pathlib import Path

from .agent import ReuseCodeAgent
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
        pushed = await client.push_directory(name, _project_root(), remote)
        if not pushed.ok:
            raise SpritesError(f"could not sync ReuseCode to Sprite {name}: {pushed.stderr or pushed.raw}")

        install_and_run = (
            f"cd -- {shlex.quote(remote)} && "
            "if ! command -v uv >/dev/null 2>&1; then "
            "pip install --user -q uv || python3 -m pip install --user -q uv; fi && "
            'export PATH="$HOME/.local/bin:$PATH" && '
            "uv venv --python python3 .venv >/dev/null 2>&1 || true && "
            "uv pip install --python .venv/bin/python -q -e '.[agent,dev]' && "
            '.venv/bin/reusecode run "$REUSECODE_IDEA" --json'
        )
        argv = ["bash", "-c", install_and_run]
        if not implement:
            argv[-1] += " --no-implement"
        result = await client.exec(
            name,
            argv,
            env={
                "REUSECODE_IDEA": idea,
                "REUSECODE_ROOT": "/work",
                "REUSECODE_OFFLINE": "0",
            },
            timeout=1800,
        )
        if not result.ok:
            reason = "Sprite run timed out" if result.timed_out else (result.stderr or result.stdout)
            raise SpritesError(f"ReuseCode failed inside Sprite {name}: {reason[-1200:]}")
        try:
            return RunReport.model_validate_json(result.stdout)
        except Exception as exc:
            raise SpritesError(f"Sprite {name} returned an invalid run report: {result.stdout[-1200:]}") from exc
    finally:
        await client.aclose()


async def _run_sprite_agent(
    message: str, message_history: str = "", workspace_ref: dict | None = None
) -> dict:
    """Run one Gemini coding-agent turn inside the configured Sprite."""
    from .sprites import SpritesError

    settings = Settings.from_env()
    gemini_key = os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")
    if not gemini_key:
        raise SpritesError("Gemini is not configured. Add GOOGLE_API_KEY as a Fly Machine secret.")

    client = _sprites_client()
    try:
        await client.ensure_sprite(settings.sprite_name)
        pushed = await client.push_directory(settings.sprite_name, _project_root(), settings.sprite_remote_dir)
        if not pushed.ok:
            raise SpritesError(
                f"could not sync ReuseCode to Sprite {settings.sprite_name}: {pushed.stderr or pushed.raw}"
            )

        remote = settings.sprite_remote_dir
        script = (
            f"cd -- {shlex.quote(remote)} && "
            "if ! command -v uv >/dev/null 2>&1; then "
            "pip install --user -q uv || python3 -m pip install --user -q uv; fi && "
            'export PATH="$HOME/.local/bin:$PATH" && '
            "uv venv --python python3 .venv >/dev/null 2>&1 || true && "
            "uv pip install --python .venv/bin/python -q -e '.[agent,dev]' && "
            ".venv/bin/reusecode agent-chat"
        )
        result = await client.exec(
            settings.sprite_name,
            ["bash", "-c", script],
            env={
                "GOOGLE_API_KEY": gemini_key,
                "REUSECODE_MODEL": settings.agent_model or settings.model_name,
                "REUSECODE_CHAT_REQUEST": json.dumps(
                    {
                        "message": message,
                        "message_history": message_history,
                        "workspace_ref": workspace_ref,
                    },
                    separators=(",", ":"),
                ),
                "REUSECODE_ROOT": "/work",
                "REUSECODE_OFFLINE": "0",
            },
            timeout=1800,
        )
        if not result.ok:
            reason = "Sprite agent timed out" if result.timed_out else (result.stderr or result.stdout)
            raise SpritesError(f"Gemini agent failed inside Sprite {settings.sprite_name}: {reason[-2000:]}")
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise SpritesError(f"Sprite returned an invalid agent response: {result.stdout[-1200:]}") from exc
    finally:
        await client.aclose()


def _cmd_agent_chat(_args: argparse.Namespace) -> int:
    """Run a Gemini-powered, multi-turn coding-agent session inside a Sprite."""
    from .agent import ReuseCodeAgent, build_agent
    from .sprites import SpritesError

    request = json.loads(os.environ.get("REUSECODE_CHAT_REQUEST", "{}"))
    message = str(request.get("message", "")).strip()
    if not message:
        raise SpritesError("chat message is required")
    if not (os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")):
        raise SpritesError("GOOGLE_API_KEY is required for the Gemini coding agent")

    async def _run() -> dict:
        from pydantic_ai.messages import ModelMessagesTypeAdapter

        deps = ReuseCodeAgent()
        try:
            history_json = request.get("message_history", "")
            history = ModelMessagesTypeAdapter.validate_json(history_json) if history_json else None
            # When a workspace_ref is supplied, pass it so the harness agent
            # reattaches to the existing Sprite instead of creating a new one.
            workspace_ref_data = request.get("workspace_ref")
            workspace_kwarg: dict = {}
            if workspace_ref_data and isinstance(workspace_ref_data, dict):
                try:
                    from pydantic_ai.workspaces import WorkspaceRef

                    workspace_kwarg["workspace"] = WorkspaceRef(**workspace_ref_data)
                except Exception:
                    pass  # Ignore malformed refs; fall through to a fresh Sprite.
            agent = build_agent()
            result = await agent.run(message, deps=deps, message_history=history, **workspace_kwarg)
            tool_calls: list[str] = []
            for model_message in result.new_messages():
                for part in model_message.parts:
                    if getattr(part, "part_kind", "") == "tool-call":
                        name = getattr(part, "tool_name", "")
                        if name and name not in tool_calls:
                            tool_calls.append(name)
            # Expose the workspace ref so the next turn can reuse the same
            # Sprite without carrying the full message history.
            workspace_ref = getattr(getattr(result, "workspace", None), "ref", None)
            response: dict = {
                "response": str(result.output),
                "message_history": result.all_messages_json().decode("utf-8"),
                "tool_calls": tool_calls,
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

        def do_GET(self) -> None:  # noqa: N802
            # Strip any query string so /?  and / both serve the page.
            path = self.path.split("?", 1)[0]
            if path in {"/", "/index.html"}:
                self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
            elif path == "/healthz":
                self._send(200, b'{"status":"ok"}', "application/json")
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self) -> None:  # noqa: N802
            if self.path not in {"/api/chat", "/api/run"}:
                self._send(404, b"not found", "text/plain")
                return

            origin = self.headers.get("Origin", "")
            host = self.headers.get("Host", "")
            # Fly.io's proxy strips Sec-Fetch-* headers, so we cannot rely on
            # Sec-Fetch-Site for same-origin enforcement. Matching Origin against
            # Host is sufficient: the browser always sends Origin on cross-origin
            # POST requests, and same-origin fetches match the page's host.
            # /api/run is unauthenticated (deterministic pipeline, no secrets).
            same_origin_browser = (
                self.path == "/api/chat"
                and bool(host)
                and origin in {f"https://{host}", f"http://{host}"}
            )
            if self.path == "/api/chat" and not same_origin_browser:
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
            workspace_ref = payload.get("workspace_ref")
            if workspace_ref is not None and not isinstance(workspace_ref, dict):
                self._send(400, b'{"error":"workspace_ref must be an object"}', "application/json")
                return

            # The browser chat is a real multi-turn Gemini agent. Gemini and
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
                emit("sprite", "Starting the Gemini coding agent inside your Sprite")
                from threading import Event, Thread

                heartbeat_stop = Event()

                def heartbeat() -> None:
                    while not heartbeat_stop.wait(15):
                        _sse({"stage": "heartbeat"})

                heartbeat_thread = Thread(target=heartbeat, daemon=True)
                heartbeat_thread.start()
                try:
                    result = asyncio.run(_run_sprite_agent(message, history, workspace_ref))
                finally:
                    heartbeat_stop.set()
                    heartbeat_thread.join(timeout=1)
                for tool in result.get("tool_calls", []):
                    emit("tool", tool)
                _sse({"stage": "done", **result})
            except Exception as exc:  # surface pipeline failures to the UI
                _sse({"stage": "error", "message": str(exc)})

        def log_message(self, *args: object) -> None:  # keep the console quiet
            return

    return Handler


def _serve_deterministic(host: str, port: int) -> int:
    """Serve the browser chat and authenticated JSON API over the pipeline."""
    from http.server import ThreadingHTTPServer

    server = ThreadingHTTPServer((host, port), _make_handler(_CHAT_PAGE))
    print(f"ReuseCode web service running at http://{host}:{port} (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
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

            idea_env = {"REUSECODE_IDEA": args.idea, "REUSECODE_ROOT": "/work"}
            script = (
                f"cd -- {shlex.quote(remote)} && "
                "if ! command -v uv >/dev/null 2>&1; then pip install --user -q uv || python3 -m pip install --user -q uv; fi && "
                'export PATH="$HOME/.local/bin:$PATH" && '
                "uv venv --python python3 .venv >/dev/null 2>&1 || true && "
                "uv pip install --python .venv/bin/python -q -e '.[agent,dev]' && "
                '.venv/bin/reusecode run "$REUSECODE_IDEA"'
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


_CHAT_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<meta name="theme-color" content="#111318" />
<title>ReuseCode — reuse-first coding agent</title>
<style>
  :root{color-scheme:dark;--bg:#111318;--panel:#191c23;--line:#292d37;--muted:#9ca3b4;--text:#eef0f6;--accent:#b7f36b;--accent-ink:#17200d;--blue:#9bbcff}
  *{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif}
  .layout{min-height:100vh;display:grid;grid-template-columns:252px minmax(0,1fr)}aside{border-right:1px solid var(--line);padding:22px 16px;background:#15171d;display:flex;flex-direction:column;gap:22px}
  .brand{display:flex;align-items:center;gap:11px;padding:3px 7px;font-weight:700;letter-spacing:-.03em;font-size:17px}.mark{width:28px;height:28px;border-radius:9px;background:var(--accent);color:var(--accent-ink);display:grid;place-items:center;font-weight:900}
  .new{background:#22262f;border:1px solid #353a46;color:var(--text);border-radius:10px;padding:11px 12px;text-align:left;font:inherit;cursor:pointer}.new:hover,.suggestion:hover{border-color:#596174;background:#20232b}
  .side-label{padding:0 8px;color:var(--muted);font-size:11px;text-transform:uppercase;letter-spacing:.12em}.side-note{margin-top:auto;color:var(--muted);font-size:12px;padding:0 8px}
  main{min-width:0;display:flex;flex-direction:column;min-height:100vh}.top{height:66px;border-bottom:1px solid var(--line);display:flex;align-items:center;justify-content:space-between;padding:0 clamp(18px,4vw,54px)}.top-title{font-weight:600}.status{font-size:12px;color:#c8e7a1;display:flex;gap:8px;align-items:center}.dot{width:7px;height:7px;border-radius:50%;background:var(--accent);box-shadow:0 0 12px #b7f36680}
  .conversation{width:min(860px,100%);margin:0 auto;flex:1;padding:32px 28px 24px;display:flex;flex-direction:column}.welcome{margin:auto 0;text-align:center;padding:40px 0 28px}.eyebrow{color:var(--accent);font-size:12px;font-weight:650;letter-spacing:.13em;text-transform:uppercase}.welcome h1{font-size:clamp(30px,5vw,46px);line-height:1.1;letter-spacing:-.055em;margin:14px 0 12px}.welcome p{color:var(--muted);max-width:560px;margin:0 auto 27px}.suggestions{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;max-width:680px;margin:0 auto}.suggestion{border:1px solid var(--line);background:#171a20;color:#dfe3ec;border-radius:12px;text-align:left;padding:13px 15px;font:13px/1.45 inherit;cursor:pointer}
  #messages{display:flex;flex-direction:column;gap:22px;padding:8px 0 24px}.message{max-width:100%;display:flex;gap:12px;align-items:flex-start}.message.user{align-self:flex-end;max-width:min(78%,680px);background:#252a34;border:1px solid #333946;border-radius:17px 17px 4px 17px;padding:12px 15px}.avatar{flex:0 0 28px;height:28px;border-radius:9px;background:var(--accent);color:var(--accent-ink);display:grid;place-items:center;font-size:12px;font-weight:800}.bubble{min-width:0;flex:1;padding:3px 0;white-space:pre-wrap;overflow-wrap:anywhere}.agent-name{font-size:12px;color:var(--muted);margin:0 0 5px}.activity{font-size:12px;color:var(--muted);margin-top:9px;display:flex;flex-wrap:wrap;gap:6px}.chip{border:1px solid var(--line);border-radius:99px;padding:2px 8px;color:#c0c6d3}.error{color:#ffaaa5}
  .composer-wrap{position:sticky;bottom:0;background:linear-gradient(transparent,var(--bg) 18%);padding:20px 0 10px}.composer{background:#1b1e25;border:1px solid #383d49;border-radius:16px;padding:10px 12px 9px;box-shadow:0 10px 35px #0003}.composer:focus-within{border-color:#69784f}.composer textarea{display:block;width:100%;resize:vertical;min-height:56px;max-height:220px;border:0;outline:0;background:transparent;color:var(--text);font:inherit;padding:7px 7px}.composer textarea::placeholder{color:#777f8f}.compose-foot{display:flex;align-items:center;justify-content:space-between;padding:2px 3px 0 7px;color:var(--muted);font-size:11px}.send{border:0;border-radius:9px;background:var(--accent);color:var(--accent-ink);font:700 13px inherit;padding:8px 14px;cursor:pointer}.send:disabled{opacity:.55;cursor:wait}.footer-note{text-align:center;color:#767e8c;font-size:11px;padding:4px 0 6px}
  .compose-actions{display:flex;gap:8px}.message.user{white-space:pre-wrap}.plan{border:1px solid #3a404d;background:#232833;color:#dfe3ec;border-radius:9px;font:600 13px inherit;padding:8px 12px;cursor:pointer}.plan:hover{border-color:#596174}
  .md p{margin:0 0 9px}.md h2,.md h3,.md h4{margin:12px 0 6px;letter-spacing:-.02em}.md ul{margin:0 0 9px;padding-left:20px}.md li{margin:2px 0}.md code{background:#12141a;border:1px solid var(--line);border-radius:5px;padding:1px 5px;font:12px ui-monospace,SFMono-Regular,Menlo,monospace}
  .codewrap{position:relative;margin:8px 0}.codewrap pre{margin:0;background:#0e1015;border:1px solid var(--line);border-radius:10px;padding:12px;overflow:auto}.codewrap code{background:none;border:0;padding:0;font:12px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace}.copy{position:absolute;top:8px;right:8px;border:1px solid #3a404d;background:#1c2029;color:#c4cad6;border-radius:7px;font:11px inherit;padding:3px 8px;cursor:pointer}.copy:hover{border-color:#596174}
  .report{border:1px solid var(--line);background:#14161c;border-radius:13px;padding:14px 15px;margin-top:6px}.report-head{display:flex;align-items:center;gap:9px;margin-bottom:9px}.report-title{font-weight:650}
  .verdict{font:700 11px inherit;letter-spacing:.06em;text-transform:uppercase;padding:3px 9px;border-radius:99px;border:1px solid #3a404d;color:#dfe3ec}.v-use{background:#1d2c16;border-color:#3f6b26;color:#b7f36b}.v-fork{background:#2a2411;border-color:#6b5a1f;color:#f0d27a}.v-combine{background:#16222c;border-color:#28506b;color:#8fc6f0}.v-build{background:#1b2030;border-color:#3b477a;color:#9bbcff}.v-insufficientevidence{background:#241a1a;border-color:#6b2f2f;color:#ffaaa5}
  .report-summary{margin:4px 0 10px;color:#d7dbe4}.report-sub{margin:11px 0 5px;color:var(--muted);font-size:11px;text-transform:uppercase;letter-spacing:.1em}.report-list{margin:0;padding-left:19px}.report-list li{margin:3px 0}.kv{margin:3px 0;color:#d7dbe4}.kv b{color:var(--muted);font-weight:600;margin-right:6px}
  .cand{border:1px solid var(--line);border-radius:10px;padding:9px 11px;margin:7px 0;background:#171a21}.cand-top{display:flex;justify-content:space-between;gap:10px;font-weight:600}.cand-meta{color:var(--muted);font-size:12px;margin:3px 0 6px}.score{color:var(--accent);font-variant-numeric:tabular-nums}
  .fit{display:flex;gap:8px;align-items:baseline;font-size:12px;margin:2px 0;flex-wrap:wrap}.fit-covered{color:#b7f36b}.fit-partial{color:#f0d27a}.fit-missing{color:#ffaaa5}.fit-ev{color:var(--muted);margin-left:auto}
  @media(max-width:720px){.layout{grid-template-columns:1fr}aside{display:none}.conversation{padding:22px 16px 16px}.top{padding:0 18px}.suggestions{grid-template-columns:1fr}.message.user{max-width:90%}.welcome{padding-top:22px}}
</style>
</head>
<body>
<div class="layout">
  <aside><div class="brand"><span class="mark">R</span> ReuseCode</div><button class="new" id="newChat">＋&nbsp; New chat</button><div class="side-label">Your workspace</div><div class="side-note">Research first. Build on proven code.<br><br>Gemini runs inside your Fly Sprite. GitHub access stays with the Sprite Connector.</div></aside>
  <main><header class="top"><div class="top-title">Coding workspace</div><div class="status"><span class="dot"></span> Sprite ready&nbsp; · &nbsp;Gemini</div></header>
    <section class="conversation"><div id="welcome" class="welcome"><div class="eyebrow">Reuse before you build</div><h1>What are we making?</h1><p>Describe the project or coding task. ReuseCode researches GitHub implementations first, explains its evidence, then works in the Sprite when you ask it to build.</p><div class="suggestions"><button class="suggestion">Find a solid Python + SQLite school management foundation, then add student enrollment and academic reports.</button><button class="suggestion">Compare open-source issue trackers for a small team. Inspect their tests, licenses, and extension points.</button></div></div>
      <div id="messages" aria-live="polite" aria-label="Conversation"></div>
      <div class="composer-wrap"><div id="form" class="composer" role="form"><textarea id="message" rows="2" placeholder="Ask ReuseCode to research a project or work on code…"></textarea><div class="compose-foot"><span>Enter to send · Shift + Enter for a new line</span><span class="compose-actions"><button class="plan" id="plan" type="button">Research plan</button><button class="send" id="send" type="button">Send&nbsp; ↗</button></span></div></div><div class="footer-note">Research and code execution run in an isolated Fly.io Sprite.</div></div>
    </section>
  </main>
</div>
<script>
  const messagesEl=document.getElementById('messages'), welcome=document.getElementById('welcome'), input=document.getElementById('message'), send=document.getElementById('send');
  function readSession(key,fallback){try{return sessionStorage.getItem(key)||fallback}catch{return fallback}}
  function writeSession(key,value){try{sessionStorage.setItem(key,value)}catch{}}
  let transcript;try{transcript=JSON.parse(readSession('reusecode-transcript','[]'));if(!Array.isArray(transcript))transcript=[]}catch{transcript=[]}
  let messageHistory=readSession('reusecode-history','');
  function esc(s){return String(s==null?'':s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]))}
  function mdInline(t){return esc(t).replace(/`([^`]+)`/g,'<code>$1</code>').replace(/\*\*([^*]+)\*\*/g,'<strong>$1</strong>')}
  function md(src){const lines=String(src||'').replace(/\r\n/g,'\n').split('\n');let out='',inCode=false,buf=[],inList=false;
    const closeList=()=>{if(inList){out+='</ul>';inList=false}};
    for(const line of lines){const fence=/^\s*```/.test(line);
      if(fence){if(inCode){out+='<div class="codewrap"><button class="copy" type="button">Copy</button><pre><code>'+esc(buf.join('\n'))+'</code></pre></div>';buf=[];inCode=false}else{closeList();inCode=true}continue}
      if(inCode){buf.push(line);continue}
      if(/^\s*[-*]\s+/.test(line)){if(!inList){out+='<ul>';inList=true}out+='<li>'+mdInline(line.replace(/^\s*[-*]\s+/,''))+'</li>';continue}
      closeList();
      const h=line.match(/^(#{1,3})\s+(.*)$/);
      if(h){const lvl=h[1].length+1;out+='<h'+lvl+'>'+mdInline(h[2])+'</h'+lvl+'>';continue}
      if(line.trim()==='')continue;
      out+='<p>'+mdInline(line)+'</p>'}
    if(inCode)out+='<div class="codewrap"><pre><code>'+esc(buf.join('\n'))+'</code></pre></div>';
    closeList();return out}
  function subBlock(title,items){const d=document.createElement('div');const t=document.createElement('div');t.className='report-sub';t.textContent=title;d.append(t);const ul=document.createElement('ul');ul.className='report-list';items.forEach(i=>{const li=document.createElement('li');li.textContent=i;ul.append(li)});d.append(ul);return d}
  function reportCard(r){r=r||{};const wrap=document.createElement('div');wrap.className='report';
    const head=document.createElement('div');head.className='report-head';
    const verdict=(r.plan&&r.plan.recommended_verdict)||'InsufficientEvidence';
    const badge=document.createElement('span');badge.className='verdict v-'+String(verdict).toLowerCase().replace(/[^a-z]/g,'');badge.textContent=verdict;head.append(badge);
    const title=document.createElement('span');title.className='report-title';title.textContent=(r.spec&&r.spec.title)||'Reuse report';head.append(title);wrap.append(head);
    const p=r.plan;
    if(p){if(p.recommended_repository){const kv=document.createElement('div');kv.className='kv';kv.innerHTML='<b>Foundation</b> '+esc(p.recommended_repository)+(p.recommended_commit?' @ '+esc(String(p.recommended_commit).slice(0,10)):'');wrap.append(kv)}
      if(p.summary){const s=document.createElement('p');s.className='report-summary';s.textContent=p.summary;wrap.append(s)}
      if(p.next_steps&&p.next_steps.length)wrap.append(subBlock('Next steps',p.next_steps));
      if(p.risks&&p.risks.length)wrap.append(subBlock('Risks',p.risks))}
    const evals=(r.evaluations||[]).slice().sort((a,b)=>(b.score||0)-(a.score||0));
    if(evals.length){const t=document.createElement('div');t.className='report-sub';t.textContent='Candidate evidence';wrap.append(t);
      evals.forEach(ev=>{const c=document.createElement('div');c.className='cand';const top=document.createElement('div');top.className='cand-top';const n=document.createElement('span');n.textContent=ev.full_name||'unknown';const sc=document.createElement('span');sc.className='score';sc.textContent=(ev.score==null?'':ev.score);top.append(n,sc);c.append(top);
        const meta=document.createElement('div');meta.className='cand-meta';meta.textContent=[ev.verdict,ev.license_spdx||'license unknown',ev.commit_sha?String(ev.commit_sha).slice(0,10):''].filter(Boolean).join(' · ');c.append(meta);
        (ev.feature_breakdown||[]).forEach(f=>{const row=document.createElement('div');row.className='fit';const fn=document.createElement('span');fn.textContent=f.feature_name;const st=document.createElement('span');st.className='fit-'+String(f.status||'').toLowerCase();st.textContent=f.status;const evd=document.createElement('span');evd.className='fit-ev';evd.textContent=f.evidence_type+(f.evidence_location?(' @ '+f.evidence_location):'');row.append(fn,st,evd);c.append(row)});
        wrap.append(c)})}
    return wrap}
  function render(role,text,tools=[]){welcome.hidden=true;const row=document.createElement('div');row.className='message '+(role==='user'?'user':'assistant');if(role==='assistant'){const avatar=document.createElement('div');avatar.className='avatar';avatar.textContent='R';row.appendChild(avatar);const body=document.createElement('div');body.className='bubble';const name=document.createElement('div');name.className='agent-name';name.textContent='ReuseCode';body.append(name);const content=document.createElement('div');content.className='md';content.innerHTML=md(text);body.append(content);if(tools.length){const activity=document.createElement('div');activity.className='activity';const label=document.createElement('span');label.textContent='Sprite tools';activity.append(label);tools.forEach(t=>{const chip=document.createElement('span');chip.className='chip';chip.textContent=t;activity.append(chip)});body.append(activity)}row.append(body)}else{row.textContent=text}messagesEl.append(row);row.scrollIntoView({behavior:'smooth',block:'end'});return row}
  function restore(){if(transcript.length)transcript.forEach(m=>{const row=render(m.role,m.content,m.tools||[]);if(m.report){const content=row.querySelector('.bubble').lastElementChild;content.replaceChildren(reportCard(m.report))}})}
  restore();
  document.querySelectorAll('.suggestion').forEach(b=>b.onclick=()=>{input.value=b.textContent;input.focus()});
  document.getElementById('newChat').onclick=()=>{transcript=[];messageHistory='';try{sessionStorage.removeItem('reusecode-transcript');sessionStorage.removeItem('reusecode-history')}catch{}messagesEl.replaceChildren();welcome.hidden=false;input.focus()};
  async function submitMessage(){const text=input.value.trim();if(!text||send.disabled)return;input.value='';send.disabled=true;render('user',text);transcript.push({role:'user',content:text});writeSession('reusecode-transcript',JSON.stringify(transcript));const pending=render('assistant','Starting the Gemini agent in your Sprite…');const body=pending.querySelector('.bubble');const content=body.lastElementChild;const activities=document.createElement('div');activities.className='activity';body.append(activities);
    try {
      const resp=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({message:text,message_history:messageHistory})});
      if(!resp.ok)throw new Error((await resp.text())||('HTTP '+resp.status));
      const reader=resp.body.getReader(),dec=new TextDecoder();let buf='',tools=[];
      for(;;){const part=await reader.read();if(part.done)break;buf+=dec.decode(part.value,{stream:true});let idx;while((idx=buf.indexOf('\n\n'))>=0){const chunk=buf.slice(0,idx);buf=buf.slice(idx+2);for(const line of chunk.split('\n')){if(!line.startsWith('data: '))continue;const ev=JSON.parse(line.slice(6));if(ev.stage==='tool'){tools.push(ev.message);activities.replaceChildren();const label=document.createElement('span');label.textContent='Used';activities.append(label);tools.forEach(t=>{const chip=document.createElement('span');chip.className='chip';chip.textContent=t;activities.append(chip)})}else if(ev.stage==='done'){content.textContent=ev.response||'No response returned.';messageHistory=ev.message_history||messageHistory;writeSession('reusecode-history',messageHistory);transcript.push({role:'assistant',content:content.textContent,tools});writeSession('reusecode-transcript',JSON.stringify(transcript))}else if(ev.stage==='error'){content.textContent='Error: '+ev.message;content.classList.add('error')}}}}
    }catch(err){content.textContent='The agent could not finish this turn: '+err.message;content.classList.add('error');transcript.push({role:'assistant',content:content.textContent});writeSession('reusecode-transcript',JSON.stringify(transcript))}
    finally {
      send.disabled=false;input.focus();
    }
  }
  async function submitReport(){const text=input.value.trim();if(!text||send.disabled)return;input.value='';send.disabled=true;render('user',text);transcript.push({role:'user',content:text});writeSession('reusecode-transcript',JSON.stringify(transcript));const row=render('assistant','Running the reuse research pipeline inside your Sprite…');const content=row.querySelector('.bubble').lastElementChild;
    try {
      const resp=await fetch('/api/run',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({idea:text})});
      const data=await resp.json().catch(()=>({}));
      if(!resp.ok)throw new Error(data.error||('HTTP '+resp.status));
      content.replaceChildren(reportCard(data.report));
      transcript.push({role:'assistant',content:'Reuse report',report:data.report});writeSession('reusecode-transcript',JSON.stringify(transcript))
    }catch(err){content.textContent='The research run failed: '+err.message;content.classList.add('error')}
    finally {
      send.disabled=false;input.focus();
    }
  }
  document.getElementById('plan').addEventListener('click',submitReport);
  messagesEl.addEventListener('click',e=>{const b=e.target;if(b&&b.classList&&b.classList.contains('copy')){const code=b.parentElement.querySelector('code');if(code&&navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(code.textContent)}b.textContent='Copied';setTimeout(()=>{b.textContent='Copy'},1200)}});
  send.addEventListener('click',submitMessage);
  input.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();submitMessage()}});
</script>
</body>
</html>
"""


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

    web = sub.add_parser("web", help="start the idea intake web chat")
    web.add_argument("--host", default="0.0.0.0")
    web.add_argument("--port", type=int, default=8090)
    web.add_argument("--engine", choices=["auto", "pydantic-ai", "builtin"], default="auto")
    web.add_argument("--offline", action="store_true")
    web.set_defaults(func=_cmd_web)

    agent_chat = sub.add_parser("agent-chat", help="run a Gemini coding-agent turn inside a Sprite")
    agent_chat.set_defaults(func=_cmd_agent_chat)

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

    gateway = sprite_sub.add_parser("gateway", help="list connectors granted to Sprites")
    gateway.set_defaults(func=_cmd_sprite_gateway)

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
