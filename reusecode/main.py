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

    # The Sprite discovers its own Gemini connector via /v1/gateway/list once
    # it is running — no gateway resolution needed on the controller side.
    # If REUSECODE_GEMINI_GATEWAY_URL or GOOGLE_API_KEY are set in the
    # controller environment, forward them so local overrides still work.
    model_env: dict[str, str] = {
        "REUSECODE_MODEL": settings.agent_model or settings.model_name,
    }
    if settings.gemini_gateway_url:
        model_env["REUSECODE_GEMINI_GATEWAY_URL"] = settings.gemini_gateway_url
    elif os.environ.get("GOOGLE_API_KEY"):
        model_env["GOOGLE_API_KEY"] = os.environ["GOOGLE_API_KEY"]
    elif os.environ.get("GEMINI_API_KEY"):
        model_env["GOOGLE_API_KEY"] = os.environ["GEMINI_API_KEY"]
    # If none of the above are set the Sprite will discover the connector itself.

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
                **model_env,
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
    """Run a Gemini coding-agent session inside a Sprite.

    Model gateway resolution order:
    1. REUSECODE_GEMINI_GATEWAY_URL — explicit override (forwarded by controller).
    2. Auto-discovery via /v1/gateway/list — works inside a Sprite with the
       Gemini connector granted; no env var or token required.
    3. GOOGLE_API_KEY / GEMINI_API_KEY — direct key fallback.
    """
    from .agent import ReuseCodeAgent, build_agent
    from .connectors.gateway import discover_connector_gateway
    from .sprites import SpritesError

    request = json.loads(os.environ.get("REUSECODE_CHAT_REQUEST", "{}"))
    message = str(request.get("message", "")).strip()
    if not message:
        raise SpritesError("chat message is required")

    gemini_gateway_url = os.environ.get("REUSECODE_GEMINI_GATEWAY_URL", "").strip()
    google_key = os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")

    if not gemini_gateway_url and not google_key:
        # Running inside a Sprite — try to discover the Gemini connector.
        # Try common provider name variants used by the Sprites API.
        async def _discover_gemini() -> str:
            import httpx
            from .connectors.gateway import GATEWAY_LIST_URL, _extract_connector_gateway
            async with httpx.AsyncClient(timeout=15.0) as http:
                try:
                    resp = await http.get(GATEWAY_LIST_URL, headers={"Accept": "application/json"})
                    if resp.status_code == 200:
                        payload = resp.json()
                        print(f"[reusecode] gateway/list payload: {payload}", file=sys.stderr)
                        for name in ("gemini", "google", "google-gemini", "ai-gemini"):
                            url = _extract_connector_gateway(payload, name)
                            if url:
                                print(f"[reusecode] found Gemini gateway via provider={name!r}: {url}", file=sys.stderr)
                                return url
                    else:
                        print(f"[reusecode] gateway/list returned {resp.status_code}: {resp.text[:300]}", file=sys.stderr)
                except Exception as exc:
                    print(f"[reusecode] gateway/list error: {exc}", file=sys.stderr)
            return ""
        gemini_gateway_url = asyncio.run(_discover_gemini())

    if not gemini_gateway_url and not google_key:
        raise SpritesError(
            "No Gemini model gateway configured. Add the Gemini Sprites Connector "
            "in the Sprites dashboard (AI Inference → Gemini) and grant it to this "
            "Sprite, or set GOOGLE_API_KEY."
        )

    if gemini_gateway_url:
        # Build a GoogleProvider that points at the Sprites Connector gateway
        # instead of generativelanguage.googleapis.com.  The gateway injects
        # the real Google API key; the Sprite itself holds no credential.
        # We use a dummy api_key so the SDK doesn't raise "API key required".
        import google.genai as genai
        from google.genai.types import HttpOptions
        from pydantic_ai.providers.google import GoogleProvider
        _genai_client = genai.Client(
            api_key="sprites-connector",
            http_options=HttpOptions(base_url=gemini_gateway_url + "/v1beta"),
        )
        _provider = GoogleProvider(client=_genai_client)
    else:
        _provider = None  # use default (GOOGLE_API_KEY from env)

    async def _run() -> dict:
        from pydantic_ai.messages import ModelMessagesTypeAdapter

        deps = ReuseCodeAgent()
        try:
            history_json = request.get("message_history", "")
            history = ModelMessagesTypeAdapter.validate_json(history_json) if history_json else None
            workspace_ref_data = request.get("workspace_ref")
            workspace_kwarg: dict = {}
            if workspace_ref_data and isinstance(workspace_ref_data, dict):
                try:
                    from pydantic_ai.workspaces import WorkspaceRef

                    workspace_kwarg["workspace"] = WorkspaceRef(**workspace_ref_data)
                except Exception:
                    pass
            agent = build_agent(provider=_provider)
            result = await agent.run(message, deps=deps, message_history=history, **workspace_kwarg)
            tool_calls: list[str] = []
            for model_message in result.new_messages():
                for part in model_message.parts:
                    if getattr(part, "part_kind", "") == "tool-call":
                        name = getattr(part, "tool_name", "")
                        if name and name not in tool_calls:
                            tool_calls.append(name)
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
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"/>
<title>ReuseCode</title>
<style>
:root{
  --bg:#0d0f14;--surface:#13161d;--panel:#181b23;--border:#252934;--border2:#2e3340;
  --text:#e8ecf4;--muted:#6b7488;--dim:#404758;
  --green:#7bc96f;--green-bg:#0f1f10;--green-border:#1e3d1e;
  --yellow:#d4a843;--yellow-bg:#1f1a0e;--yellow-border:#3d3010;
  --blue:#6b9ff0;--blue-bg:#0e1525;--blue-border:#1a2e50;
  --red:#e06c75;--red-bg:#1e0f10;--red-border:#3d1a1c;
  --accent:#7bc96f;--accent2:#5aa34f;
  --mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  --sans:Inter,ui-sans-serif,system-ui,-apple-system,sans-serif;
}
*{box-sizing:border-box;margin:0;padding:0}
html,body{height:100%}
body{background:var(--bg);color:var(--text);font:14px/1.6 var(--sans);display:flex;flex-direction:column;height:100vh;height:100dvh;overflow:hidden}

/* ── top bar ── */
.topbar{height:48px;min-height:48px;border-bottom:1px solid var(--border);display:flex;align-items:center;gap:0;padding:0 16px;background:var(--surface)}
.logo{display:flex;align-items:center;gap:9px;font-weight:700;font-size:15px;letter-spacing:-.02em;padding-right:20px;border-right:1px solid var(--border)}
.logo-icon{width:26px;height:26px;border-radius:7px;background:var(--accent);color:#0d1a08;display:grid;place-items:center;font-size:12px;font-weight:900;flex-shrink:0}
.topbar-mid{flex:1;display:flex;align-items:center;gap:10px;padding:0 20px}
.sprite-badge{display:flex;align-items:center;gap:6px;font-size:12px;color:var(--muted);border:1px solid var(--border2);border-radius:6px;padding:3px 9px}
.sprite-dot{width:6px;height:6px;border-radius:50%;background:var(--green);box-shadow:0 0 8px var(--green)}
.sprite-dot.idle{background:var(--dim);box-shadow:none}
.topbar-actions{display:flex;gap:8px}
.btn-ghost{background:none;border:1px solid var(--border2);color:var(--muted);border-radius:7px;padding:5px 12px;font:inherit;font-size:12px;cursor:pointer}
.btn-ghost:hover{border-color:#4a5368;color:var(--text)}

/* ── workspace split ── */
.workspace{flex:1;display:grid;grid-template-columns:300px 1fr;overflow:hidden;min-height:0;min-width:0}

/* ── pipeline panel (left) ── */
.pipeline-panel{border-right:1px solid var(--border);display:flex;flex-direction:column;overflow:hidden;background:var(--surface)}
.panel-head{padding:12px 14px;border-bottom:1px solid var(--border);display:flex;align-items:center;justify-content:space-between}
.panel-title{font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.1em;color:var(--muted)}
.panel-clear{background:none;border:none;color:var(--dim);font:11px var(--sans);cursor:pointer;padding:2px 6px;border-radius:4px}
.panel-clear:hover{color:var(--muted)}
.pipeline-stages{flex:1;overflow-y:auto;padding:10px 0}
.stage{display:flex;gap:10px;align-items:flex-start;padding:7px 14px;position:relative}
.stage::before{content:'';position:absolute;left:22px;top:28px;bottom:-7px;width:1px;background:var(--border)}
.stage:last-child::before{display:none}
.stage-icon{width:18px;height:18px;border-radius:50%;border:1.5px solid var(--border2);display:grid;place-items:center;flex-shrink:0;margin-top:1px;font-size:9px;background:var(--panel)}
.stage-icon.done{border-color:var(--green);background:var(--green-bg);color:var(--green)}
.stage-icon.running{border-color:var(--yellow);background:var(--yellow-bg);animation:pulse 1.2s ease-in-out infinite}
.stage-icon.error{border-color:var(--red);background:var(--red-bg);color:var(--red)}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.4}}
.stage-body{min-width:0;flex:1}
.stage-name{font-size:12px;font-weight:600;color:var(--text);line-height:1.4}
.stage-detail{font-size:11px;color:var(--muted);margin-top:1px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:230px}
.stage-time{font-size:10px;color:var(--dim);margin-left:auto;flex-shrink:0;font-variant-numeric:tabular-nums}

.tool-calls{padding:4px 14px 4px 42px;display:flex;flex-wrap:wrap;gap:4px}
.tool-pill{font:10px var(--mono);border:1px solid var(--border2);border-radius:4px;padding:1px 7px;color:#8a94a8;background:var(--panel)}

.verdict-banner{margin:10px 14px;border-radius:9px;padding:10px 12px;border:1px solid}
.verdict-banner.v-use{background:var(--green-bg);border-color:var(--green-border);color:var(--green)}
.verdict-banner.v-fork{background:var(--yellow-bg);border-color:var(--yellow-border);color:var(--yellow)}
.verdict-banner.v-combine{background:var(--blue-bg);border-color:var(--blue-border);color:var(--blue)}
.verdict-banner.v-build{background:#0e1525;border-color:#1a2a4a;color:var(--blue)}
.verdict-banner.v-insufficientevidence{background:var(--red-bg);border-color:var(--red-border);color:var(--red)}
.verdict-label{font:700 10px var(--sans);letter-spacing:.1em;text-transform:uppercase;margin-bottom:3px}
.verdict-repo{font:12px var(--mono);opacity:.85;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.verdict-summary{font-size:11px;color:var(--muted);margin-top:5px;line-height:1.5}

.empty-pipeline{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;color:var(--dim);font-size:12px;padding:20px;text-align:center}
.empty-pipeline svg{opacity:.3}

/* ── main conversation ── */
.conv-panel{display:flex;flex-direction:column;overflow:hidden;min-height:0}
.messages{flex:1;min-height:0;overflow-y:auto;padding:24px 28px;display:flex;flex-direction:column;gap:20px}
.msg-user{align-self:flex-end;max-width:min(70%,620px);background:#1a1f2e;border:1px solid #272e40;border-radius:14px 14px 3px 14px;padding:11px 15px;font-size:14px;line-height:1.6;white-space:pre-wrap;word-break:break-word}
.msg-agent{display:flex;gap:12px;align-items:flex-start;max-width:min(100%,780px)}
.agent-avatar{width:28px;height:28px;border-radius:8px;background:var(--accent);color:#0d1a08;display:grid;place-items:center;font-size:11px;font-weight:800;flex-shrink:0;margin-top:2px}
.agent-body{flex:1;min-width:0}
.agent-name{font-size:11px;color:var(--muted);margin-bottom:5px;font-weight:600;letter-spacing:.03em}
.agent-content{font-size:14px;line-height:1.65;color:var(--text)}
.agent-content.error{color:var(--red)}
.agent-content.pending{color:var(--muted);font-style:italic}

/* streaming live log */
.live-log{margin-top:10px;background:var(--surface);border:1px solid var(--border);border-radius:8px;overflow:hidden}
.live-log-head{padding:6px 11px;font:11px var(--mono);color:var(--muted);border-bottom:1px solid var(--border);display:flex;align-items:center;gap:6px}
.live-log-entries{padding:8px 11px;display:flex;flex-direction:column;gap:3px;max-height:160px;overflow-y:auto}
.log-entry{font:11px var(--mono);color:#8a94a8;display:flex;gap:8px}
.log-stage{color:var(--accent);flex-shrink:0;min-width:80px}
.log-msg{color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}

/* report card */
.report-card{margin-top:12px;border:1px solid var(--border2);border-radius:11px;overflow:hidden;background:var(--surface)}
.rc-head{padding:12px 14px;border-bottom:1px solid var(--border);display:flex;align-items:center;gap:10px}
.rc-verdict{font:700 10px var(--sans);letter-spacing:.1em;text-transform:uppercase;padding:3px 10px;border-radius:99px;border:1px solid;flex-shrink:0}
.rc-title{font-weight:600;font-size:14px}
.rc-body{padding:12px 14px;display:flex;flex-direction:column;gap:10px}
.rc-foundation{font:12px var(--mono);color:var(--blue);background:var(--blue-bg);border:1px solid var(--blue-border);border-radius:6px;padding:5px 9px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.rc-summary{font-size:13px;color:#c8cedc;line-height:1.6}
.rc-section-label{font:600 10px var(--sans);text-transform:uppercase;letter-spacing:.1em;color:var(--muted);margin-bottom:5px}
.rc-list{list-style:none;display:flex;flex-direction:column;gap:3px}
.rc-list li::before{content:'→ ';color:var(--dim)}
.rc-list li{font-size:12px;color:#b0b8cc}
.cands-wrap{display:flex;flex-direction:column;gap:7px}
.cand-card{border:1px solid var(--border);border-radius:8px;padding:9px 11px;background:var(--panel)}
.cand-top{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:4px}
.cand-name{font:600 12px var(--mono);color:var(--text)}
.cand-score{font:600 12px var(--mono);color:var(--accent);flex-shrink:0}
.cand-meta{font-size:11px;color:var(--muted);margin-bottom:6px}
.feat-row{display:grid;grid-template-columns:1fr auto auto;gap:6px;align-items:baseline;font-size:11px;padding:2px 0;border-top:1px solid #1c2030}
.feat-name{color:#9da5b8;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.feat-status{font-weight:600}
.feat-status.covered{color:var(--green)}
.feat-status.partial{color:var(--yellow)}
.feat-status.missing{color:var(--red)}
.feat-ev{font:10px var(--mono);color:var(--dim);text-align:right;white-space:nowrap}

/* markdown */
.md h2,.md h3,.md h4{margin:12px 0 5px;font-weight:600;letter-spacing:-.01em}
.md p{margin-bottom:9px}
.md ul{margin:0 0 9px;padding-left:18px}
.md li{margin:2px 0}
.md code{font:12px var(--mono);background:#0d1017;border:1px solid var(--border2);border-radius:4px;padding:1px 5px}
.codewrap{position:relative;margin:8px 0}
.codewrap pre{margin:0;background:#08090e;border:1px solid var(--border);border-radius:9px;padding:12px;overflow-x:auto}
.codewrap code{background:none;border:none;padding:0;font:12px/1.55 var(--mono)}
.copy-btn{position:absolute;top:8px;right:8px;background:#1c2029;border:1px solid var(--border2);color:#8a94a8;border-radius:5px;font:11px var(--sans);padding:2px 8px;cursor:pointer}
.copy-btn:hover{color:var(--text)}

/* composer */
.composer-wrap{padding:16px 32px calc(20px + env(safe-area-inset-bottom, 0px));padding-left:max(32px, env(safe-area-inset-left, 0px) + 16px);padding-right:max(32px, env(safe-area-inset-right, 0px) + 16px);border-top:1px solid var(--border);background:var(--surface);flex-shrink:0}
.composer{background:var(--panel);border:1px solid var(--border2);border-radius:12px;overflow:hidden}
.composer:focus-within{border-color:#3d5236}
.composer textarea{display:block;width:100%;border:none;outline:none;background:transparent;color:var(--text);font:14px var(--sans);line-height:1.6;padding:12px 14px;resize:none;min-height:52px;max-height:200px}
.composer textarea::placeholder{color:var(--dim)}
.compose-bar{display:flex;align-items:center;justify-content:space-between;padding:6px 10px 8px;border-top:1px solid var(--border)}
.compose-hint{font-size:11px;color:var(--dim)}
.compose-actions{display:flex;gap:7px}
.btn-research{background:none;border:1px solid var(--border2);color:#8a94a8;border-radius:7px;padding:6px 13px;font:600 12px var(--sans);cursor:pointer}
.btn-research:hover{border-color:#4a5368;color:var(--text)}
.btn-research:disabled{opacity:.4;cursor:not-allowed}
.btn-send{background:var(--accent);border:none;color:#0d1a08;border-radius:7px;padding:6px 15px;font:700 12px var(--sans);cursor:pointer;display:flex;align-items:center;gap:5px}
.btn-send:hover{background:var(--accent2)}
.btn-send:disabled{opacity:.45;cursor:not-allowed}

/* welcome */
.welcome{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:40px 28px;text-align:center;gap:14px}
.welcome-icon{width:52px;height:52px;border-radius:16px;background:var(--green-bg);border:1px solid var(--green-border);display:grid;place-items:center;font-size:22px}
.welcome h1{font-size:clamp(22px,3.5vw,32px);font-weight:700;letter-spacing:-.04em;line-height:1.15;margin-bottom:4px}
.welcome p{font-size:14px;color:var(--muted);max-width:480px;line-height:1.65}
.suggestions{display:grid;grid-template-columns:repeat(2,1fr);gap:9px;max-width:600px;width:100%;margin-top:8px}
.sug{background:var(--surface);border:1px solid var(--border2);border-radius:10px;padding:11px 14px;text-align:left;font:13px var(--sans);line-height:1.5;color:#b8c0d0;cursor:pointer}
.sug:hover{border-color:#3d4759;color:var(--text)}
.pipeline-hint{font-size:11px;color:var(--dim);display:flex;align-items:center;gap:6px}

@media(max-width:800px){
  .workspace{grid-template-columns:1fr}
  .pipeline-panel{display:none}
  .suggestions{grid-template-columns:1fr}
  .messages{padding:16px 20px}
  .composer-wrap{
    padding-top:12px;
    padding-bottom:calc(16px + env(safe-area-inset-bottom, 0px));
    padding-left:max(20px, env(safe-area-inset-left, 0px) + 16px);
    padding-right:max(20px, env(safe-area-inset-right, 0px) + 16px);
  }
}
</style>
</head>
<body>

<div class="topbar">
  <div class="logo">
    <span class="logo-icon">R</span>
    ReuseCode
  </div>
  <div class="topbar-mid">
    <div class="sprite-badge">
      <span class="sprite-dot idle" id="spriteDot"></span>
      <span id="spriteLabel">Sprite · idle</span>
    </div>
  </div>
  <div class="topbar-actions">
    <button class="btn-ghost" id="newBtn" type="button">New session</button>
  </div>
</div>

<div class="workspace">

  <!-- pipeline trace panel -->
  <div class="pipeline-panel">
    <div class="panel-head">
      <span class="panel-title">Pipeline trace</span>
      <button class="panel-clear" id="clearTrace" type="button">Clear</button>
    </div>
    <div id="pipelineBody" class="pipeline-stages">
      <div class="empty-pipeline" id="emptyPipeline">
        <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="12" cy="12" r="10"/><path d="M12 8v4l3 3"/></svg>
        Stage events will appear here as the agent runs.
      </div>
    </div>
  </div>

  <!-- main conversation -->
  <div class="conv-panel">
    <div class="messages" id="messages">
      <div class="welcome" id="welcome">
        <div class="welcome-icon">🔍</div>
        <div>
          <h1>Discover before you generate</h1>
          <p>ReuseCode searches GitHub for existing implementations, inspects source and tests for evidence, then recommends USE / FORK / BUILD before writing a line of code.</p>
        </div>
        <div class="suggestions">
          <button class="sug" type="button">Python + SQLite school management system — student registration, RBAC, academic reports.</button>
          <button class="sug" type="button">Compare open-source issue trackers. Inspect tests, licenses, and plugin APIs for a small team.</button>
          <button class="sug" type="button">Find a FastAPI + PostgreSQL REST template with auth, migrations and OpenAPI docs.</button>
          <button class="sug" type="button">Research CLI tools for syncing dotfiles. I want git-based, cross-platform, with profiles.</button>
        </div>
        <div class="pipeline-hint">
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z"/></svg>
          Pipeline stages stream into the left panel in real time
        </div>
      </div>
    </div>

    <div class="composer-wrap">
      <div class="composer">
        <textarea id="msgInput" rows="2" placeholder="Describe the project or task — ReuseCode researches first, then implements…"></textarea>
        <div class="compose-bar">
          <span class="compose-hint">Enter to send · Shift+Enter for newline</span>
          <div class="compose-actions">
            <button class="btn-research" id="planBtn" type="button">Research plan</button>
            <button class="btn-send" id="sendBtn" type="button">
              <svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor"><path d="M2 21l21-9L2 3v7l15 2-15 2z"/></svg>
              Send
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>

</div>

<script>
'use strict';
const $ = id => document.getElementById(id);
const messagesEl=$('messages'), welcomeEl=$('welcome'), inputEl=$('msgInput');
const sendBtn=$('sendBtn'), planBtn=$('planBtn');
const pipelineBody=$('pipelineBody'), emptyPipeline=$('emptyPipeline');
const spriteDot=$('spriteDot'), spriteLabel=$('spriteLabel');

// ── session persistence ──────────────────────────────────────────────────────
function ss(k,fb){try{return sessionStorage.getItem(k)||fb}catch{return fb}}
function sw(k,v){try{sessionStorage.setItem(k,v)}catch{}}
let history_=ss('rc-hist','');
let transcript_;
try{transcript_=JSON.parse(ss('rc-tx','[]'));if(!Array.isArray(transcript_))transcript_=[]}catch{transcript_=[]}

// ── sprite status ────────────────────────────────────────────────────────────
function setSpriteRunning(){spriteDot.classList.remove('idle');spriteLabel.textContent='Sprite · running'}
function setSpriteIdle(){spriteDot.classList.add('idle');spriteLabel.textContent='Sprite · idle'}

// ── pipeline trace ────────────────────────────────────────────────────────────
const STAGE_ICONS={connector:'🔌',discovery:'🔍',metadata:'📋',inspect:'📄',evaluate:'⚖️',vectors:'🧠',verdict:'🏁',implement:'⚙️',sprite:'🛰',tool:'🔧',heartbeat:'·',error:'✗',done:'✓'};
const STAGE_LABELS={connector:'Connector',discovery:'Discovery',metadata:'Metadata',inspect:'Inspect',evaluate:'Evaluate',vectors:'Vectors',verdict:'Verdict',implement:'Implement',sprite:'Sprite',tool:'Tool call',heartbeat:'Heartbeat',error:'Error',done:'Done'};
let currentStageEl=null, currentStageName='', toolPillsEl=null;

function getOrCreateStage(name){
  if(currentStageName===name&&currentStageEl)return currentStageEl;
  emptyPipeline.hidden=true;
  const el=document.createElement('div');el.className='stage';
  el.innerHTML=`<div class="stage-icon running">${STAGE_ICONS[name]||'·'}</div>
    <div class="stage-body">
      <div class="stage-name">${STAGE_LABELS[name]||name}</div>
      <div class="stage-detail" id="sd-${Date.now()}"></div>
    </div>
    <div class="stage-time"></div>`;
  pipelineBody.appendChild(el);
  el._start=Date.now();
  currentStageEl=el;currentStageName=name;toolPillsEl=null;
  return el;
}
function finishStage(el,ok=true){
  if(!el)return;
  el.querySelector('.stage-icon').className='stage-icon '+(ok?'done':'error');
  const elapsed=((Date.now()-el._start)/1000).toFixed(1);
  el.querySelector('.stage-time').textContent=elapsed+'s';
}
function pushStage(stage,message){
  if(stage==='heartbeat')return;
  if(stage==='tool'){
    // tool calls accumulate as pills under the current agent stage
    if(!toolPillsEl){
      toolPillsEl=document.createElement('div');toolPillsEl.className='tool-calls';
      pipelineBody.appendChild(toolPillsEl);
    }
    const pill=document.createElement('span');pill.className='tool-pill';pill.textContent=message||stage;
    toolPillsEl.appendChild(pill);
    return;
  }
  if(currentStageEl&&currentStageName!==stage)finishStage(currentStageEl);
  const el=getOrCreateStage(stage);
  el.querySelector('.stage-detail').textContent=message||'';
  if(stage==='done'||stage==='error'){finishStage(el,stage!=='error');currentStageEl=null;currentStageName=''}
  pipelineBody.scrollTop=pipelineBody.scrollHeight;
}
function pushVerdictBanner(r){
  if(!r||!r.plan)return;
  const v=(r.plan.recommended_verdict||'').toLowerCase().replace(/[^a-z]/g,'');
  const b=document.createElement('div');
  b.className='verdict-banner v-'+v;
  b.innerHTML=`<div class="verdict-label">${r.plan.recommended_verdict||'Verdict'}</div>
    ${r.plan.recommended_repository?`<div class="verdict-repo">${esc(r.plan.recommended_repository)}</div>`:''}
    ${r.plan.summary?`<div class="verdict-summary">${esc(r.plan.summary.slice(0,200)+(r.plan.summary.length>200?'…':''))}</div>`:''}`;
  pipelineBody.appendChild(b);
  pipelineBody.scrollTop=pipelineBody.scrollHeight;
}
function clearTrace(){
  pipelineBody.innerHTML='';pipelineBody.appendChild(emptyPipeline);
  emptyPipeline.hidden=false;currentStageEl=null;currentStageName='';toolPillsEl=null;
}

// ── utilities ────────────────────────────────────────────────────────────────
function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
function mdInline(t){return esc(t).replace(/`([^`\n]+)`/g,'<code>$1</code>').replace(/\*\*([^*]+)\*\*/g,'<strong>$1</strong>').replace(/\*([^*]+)\*/g,'<em>$1</em>')}
function md(src){
  const lines=String(src||'').replace(/\r\n/g,'\n').split('\n');
  let out='',inCode=false,buf=[],inList=false,lang='';
  const closeList=()=>{if(inList){out+='</ul>';inList=false}};
  for(const line of lines){
    const fence=line.match(/^\s*```(\w*)/);
    if(fence){
      if(inCode){
        out+=`<div class="codewrap"><button class="copy-btn" type="button">Copy</button><pre><code>${esc(buf.join('\n'))}</code></pre></div>`;
        buf=[];inCode=false;lang='';
      }else{closeList();inCode=true;lang=fence[1]}
      continue;
    }
    if(inCode){buf.push(line);continue}
    if(/^\s*[-*]\s+/.test(line)){if(!inList){out+='<ul>';inList=true}out+='<li>'+mdInline(line.replace(/^\s*[-*]\s+/,''))+'</li>';continue}
    closeList();
    const h=line.match(/^(#{1,4})\s+(.*)/);
    if(h){out+=`<h${h[1].length+1}>${mdInline(h[2])}</h${h[1].length+1}>`;continue}
    if(line.trim()==='')continue;
    out+='<p>'+mdInline(line)+'</p>';
  }
  if(inCode)out+=`<div class="codewrap"><pre><code>${esc(buf.join('\n'))}</code></pre></div>`;
  closeList();return out;
}

// ── report card ───────────────────────────────────────────────────────────────
function reportCard(r){
  r=r||{};
  const wrap=document.createElement('div');wrap.className='report-card';
  const verdict=(r.plan&&r.plan.recommended_verdict)||'InsufficientEvidence';
  const vc='v-'+verdict.toLowerCase().replace(/[^a-z]/g,'');
  const verdictColors={
    'v-use':'background:#0f1f10;border-color:#1e3d1e;color:#7bc96f',
    'v-fork':'background:#1f1a0e;border-color:#3d3010;color:#d4a843',
    'v-combine':'background:#0e1525;border-color:#1a2e50;color:#6b9ff0',
    'v-build':'background:#0e1525;border-color:#1a2a4a;color:#6b9ff0',
    'v-insufficientevidence':'background:#1e0f10;border-color:#3d1a1c;color:#e06c75',
  };
  const vs=verdictColors[vc]||'';
  // header
  const head=document.createElement('div');head.className='rc-head';
  const badge=document.createElement('span');badge.className='rc-verdict';badge.setAttribute('style',vs);badge.textContent=verdict;
  const title=document.createElement('span');title.className='rc-title';title.textContent=(r.spec&&r.spec.title)||'Reuse report';
  head.append(badge,title);wrap.append(head);
  // body
  const body=document.createElement('div');body.className='rc-body';
  const p=r.plan;
  if(p){
    if(p.recommended_repository){
      const repo=document.createElement('div');repo.className='rc-foundation';
      repo.textContent=p.recommended_repository+(p.recommended_commit?' @ '+String(p.recommended_commit).slice(0,10):'');
      body.append(repo);
    }
    if(p.summary){const s=document.createElement('div');s.className='rc-summary';s.textContent=p.summary;body.append(s)}
    if(p.next_steps&&p.next_steps.length){
      const sec=document.createElement('div');
      sec.innerHTML='<div class="rc-section-label">Next steps</div>';
      const ul=document.createElement('ul');ul.className='rc-list';
      p.next_steps.forEach(i=>{const li=document.createElement('li');li.textContent=i;ul.append(li)});
      sec.append(ul);body.append(sec);
    }
    if(p.risks&&p.risks.length){
      const sec=document.createElement('div');
      sec.innerHTML='<div class="rc-section-label">Risks</div>';
      const ul=document.createElement('ul');ul.className='rc-list';
      p.risks.forEach(i=>{const li=document.createElement('li');li.textContent=i;ul.append(li)});
      sec.append(ul);body.append(sec);
    }
  }
  const evals=(r.evaluations||[]).slice().sort((a,b)=>(b.score||0)-(a.score||0));
  if(evals.length){
    const sec=document.createElement('div');
    sec.innerHTML='<div class="rc-section-label">Candidates</div>';
    const cw=document.createElement('div');cw.className='cands-wrap';
    evals.forEach(ev=>{
      const c=document.createElement('div');c.className='cand-card';
      c.innerHTML=`<div class="cand-top"><span class="cand-name">${esc(ev.full_name||'unknown')}</span><span class="cand-score">${ev.score==null?'':ev.score}</span></div>
        <div class="cand-meta">${esc([ev.verdict,ev.license_spdx||'',ev.commit_sha?String(ev.commit_sha).slice(0,10):''].filter(Boolean).join(' · '))}</div>`;
      (ev.feature_breakdown||[]).forEach(f=>{
        const row=document.createElement('div');row.className='feat-row';
        const st=String(f.status||'').toLowerCase();
        const stClass=st==='covered'?'covered':st==='partial'?'partial':'missing';
        row.innerHTML=`<span class="feat-name">${esc(f.feature_name)}</span>
          <span class="feat-status ${stClass}">${esc(f.status)}</span>
          <span class="feat-ev">${esc(f.evidence_type+(f.evidence_location?' @ '+f.evidence_location:''))}</span>`;
        c.append(row);
      });
      cw.append(c);
    });
    sec.append(cw);body.append(sec);
  }
  wrap.append(body);
  return wrap;
}

// ── render messages ───────────────────────────────────────────────────────────
function appendUserMsg(text){
  welcomeEl.hidden=true;
  const el=document.createElement('div');el.className='msg-user';el.textContent=text;
  messagesEl.append(el);el.scrollIntoView({behavior:'smooth',block:'end'});return el;
}
function appendAgentMsg(){
  welcomeEl.hidden=true;
  const row=document.createElement('div');row.className='msg-agent';
  row.innerHTML=`<div class="agent-avatar">R</div>
    <div class="agent-body">
      <div class="agent-name">ReuseCode</div>
      <div class="agent-content pending" id="ac-${Date.now()}"></div>
    </div>`;
  messagesEl.append(row);
  const content=row.querySelector('.agent-content');
  const liveLog=document.createElement('div');liveLog.className='live-log';
  liveLog.innerHTML='<div class="live-log-head"><span style="color:var(--accent)">▶</span> Running…</div><div class="live-log-entries" id="ll-'+Date.now()+'"></div>';
  content.after(liveLog);
  row.scrollIntoView({behavior:'smooth',block:'end'});
  return {row,content,liveLog,llEntries:liveLog.querySelector('.live-log-entries')};
}
function addLiveLogEntry(el,stage,message){
  if(stage==='heartbeat')return;
  const e=document.createElement('div');e.className='log-entry';
  e.innerHTML=`<span class="log-stage">${esc(stage)}</span><span class="log-msg">${esc(message||'')}</span>`;
  el.append(e);el.scrollTop=el.scrollHeight;
}
function restoreTranscript(){
  transcript_.forEach(m=>{
    if(m.role==='user'){appendUserMsg(m.content)}
    else{
      welcomeEl.hidden=true;
      const row=document.createElement('div');row.className='msg-agent';
      row.innerHTML=`<div class="agent-avatar">R</div><div class="agent-body"><div class="agent-name">ReuseCode</div><div class="agent-content"></div></div>`;
      messagesEl.append(row);
      const c=row.querySelector('.agent-content');
      if(m.report){c.replaceChildren(reportCard(m.report))}
      else{c.classList.add('md');c.innerHTML=md(m.content)}
    }
  });
}
restoreTranscript();

// ── new session ──────────────────────────────────────────────────────────────
$('newBtn').onclick=()=>{
  transcript_=[];history_='';
  try{sessionStorage.removeItem('rc-tx');sessionStorage.removeItem('rc-hist')}catch{}
  messagesEl.innerHTML='';messagesEl.appendChild(welcomeEl);welcomeEl.hidden=false;
  clearTrace();setSpriteIdle();inputEl.value='';inputEl.focus();
};
$('clearTrace').onclick=clearTrace;

// ── suggestions ───────────────────────────────────────────────────────────────
document.querySelectorAll('.sug').forEach(b=>b.onclick=()=>{inputEl.value=b.textContent.trim();inputEl.focus()});

// ── copy buttons (delegated) ─────────────────────────────────────────────────
messagesEl.addEventListener('click',e=>{
  if(e.target.classList.contains('copy-btn')){
    const code=e.target.closest('.codewrap')&&e.target.closest('.codewrap').querySelector('code');
    if(code&&navigator.clipboard){navigator.clipboard.writeText(code.textContent)}
    e.target.textContent='Copied';setTimeout(()=>e.target.textContent='Copy',1500);
  }
});

// ── submit ────────────────────────────────────────────────────────────────────
function setBusy(v){sendBtn.disabled=v;planBtn.disabled=v;if(v)setSpriteRunning();else setSpriteIdle()}

async function submitChat(){
  const text=inputEl.value.trim();if(!text||sendBtn.disabled)return;
  inputEl.value='';setBusy(true);
  appendUserMsg(text);
  transcript_.push({role:'user',content:text});sw('rc-tx',JSON.stringify(transcript_));
  clearTrace();
  const {content,liveLog,llEntries}=appendAgentMsg();
  content.textContent='';
  let tools=[];
  try{
    const resp=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({message:text,message_history:history_})});
    if(!resp.ok)throw new Error((await resp.text())||'HTTP '+resp.status);
    const reader=resp.body.getReader(),dec=new TextDecoder();let buf='';
    for(;;){
      const {done,value}=await reader.read();if(done)break;
      buf+=dec.decode(value,{stream:true});
      let idx;
      while((idx=buf.indexOf('\n\n'))>=0){
        const chunk=buf.slice(0,idx);buf=buf.slice(idx+2);
        for(const line of chunk.split('\n')){
          if(!line.startsWith('data: '))continue;
          let ev;try{ev=JSON.parse(line.slice(6))}catch{continue}
          pushStage(ev.stage,ev.message||ev.response||'');
          addLiveLogEntry(llEntries,ev.stage,ev.message||'');
          if(ev.stage==='tool')tools.push(ev.message||'');
          if(ev.stage==='done'){
            liveLog.remove();
            const resp_text=ev.response||'';
            content.classList.remove('pending');
            content.classList.add('md');
            content.innerHTML=md(resp_text);
            history_=ev.message_history||history_;sw('rc-hist',history_);
            transcript_.push({role:'assistant',content:resp_text,tools});
            sw('rc-tx',JSON.stringify(transcript_));
          }
          if(ev.stage==='error'){
            liveLog.remove();
            content.classList.remove('pending');content.classList.add('error');
            content.textContent='Error: '+(ev.message||'unknown error');
            transcript_.push({role:'assistant',content:content.textContent});
            sw('rc-tx',JSON.stringify(transcript_));
          }
        }
      }
    }
  }catch(err){
    liveLog.remove();
    content.classList.remove('pending');content.classList.add('error');
    content.textContent='Could not reach the agent: '+err.message;
    transcript_.push({role:'assistant',content:content.textContent});
    sw('rc-tx',JSON.stringify(transcript_));
  }finally{setBusy(false);inputEl.focus()}
}

async function submitPlan(){
  const text=inputEl.value.trim();if(!text||planBtn.disabled)return;
  inputEl.value='';setBusy(true);
  appendUserMsg(text);
  transcript_.push({role:'user',content:text});sw('rc-tx',JSON.stringify(transcript_));
  clearTrace();
  pushStage('discovery','Running full research pipeline…');
  const {content,liveLog}=appendAgentMsg();
  content.textContent='';
  try{
    const resp=await fetch('/api/run',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({idea:text,implement:false})});
    const data=await resp.json().catch(()=>({}));
    if(!resp.ok)throw new Error(data.error||'HTTP '+resp.status);
    liveLog.remove();
    content.classList.remove('pending');
    content.replaceChildren(reportCard(data.report||{}));
    if(data.report)pushVerdictBanner(data.report);
    finishStage(currentStageEl);currentStageEl=null;currentStageName='';
    transcript_.push({role:'assistant',content:'Research report',report:data.report||{}});
    sw('rc-tx',JSON.stringify(transcript_));
  }catch(err){
    liveLog.remove();
    content.classList.remove('pending');content.classList.add('error');
    content.textContent='Research failed: '+err.message;
    pushStage('error',err.message);
    transcript_.push({role:'assistant',content:content.textContent});
    sw('rc-tx',JSON.stringify(transcript_));
  }finally{setBusy(false);inputEl.focus()}
}

sendBtn.addEventListener('click',submitChat);
planBtn.addEventListener('click',submitPlan);
inputEl.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();submitChat()}});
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
