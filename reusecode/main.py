"""Command line and web entrypoints.

    reusecode verify                      # probe the Sprites GitHub Connector
    reusecode run "an idea" [--offline]   # run the full pipeline
    reusecode experiment [--offline]      # from-scratch vs ReuseCode baseline
    reusecode web [--engine auto]         # idea intake web chat
"""

from __future__ import annotations

import argparse
import asyncio
import hmac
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


def _serve_deterministic(host: str, port: int) -> int:
    """Serve the browser chat and authenticated JSON API over the pipeline."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    page = _CHAT_PAGE

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            if self.path in {"/", "/index.html"}:
                self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
            elif self.path == "/healthz":
                self._send(200, b'{"status":"ok"}', "application/json")
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self) -> None:  # noqa: N802
            if self.path not in {"/api/chat", "/api/run"}:
                self._send(404, b"not found", "text/plain")
                return

            api_token = os.environ.get("REUSECODE_API_TOKEN", "")
            if not api_token:
                self._send(503, b'{"error":"REUSECODE_API_TOKEN is not configured"}', "application/json")
                return
            supplied = self.headers.get("Authorization", "")
            if not supplied.startswith("Bearer ") or not hmac.compare_digest(
                supplied[7:], api_token
            ):
                self._send(401, b'{"error":"valid bearer token required"}', "application/json")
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
            idea = str(payload.get("idea", "")).strip()
            if not idea:
                self._send(400, b'{"error":"idea is required"}', "application/json")
                return

            if self.path == "/api/run":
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

            # Stream Server-Sent Events so the UI shows each pipeline stage
            # (connector -> discovery -> inspect -> evaluate -> verdict ->
            # implement) live instead of a single blocking request.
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
                emit("sprite", "syncing ReuseCode to the Sprite and running research")
                report = asyncio.run(
                    _run_sprite_pipeline(idea, implement=bool(payload.get("implement", True)))
                )
                _sse({"stage": "done", "summary": format_report(report), "plan_path": report.plan_path})
            except Exception as exc:  # surface pipeline failures to the UI
                _sse({"stage": "error", "message": str(exc)})

        def log_message(self, *args: object) -> None:  # keep the console quiet
            return

    server = ThreadingHTTPServer((host, port), Handler)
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

            from .agent import build_agent

            agent = build_agent()
            app = agent.to_web()
        except Exception as exc:  # pragma: no cover - depends on optional deps
            if engine == "pydantic-ai":
                print(f"Could not start the Pydantic AI web UI: {exc}", file=sys.stderr)
                return 1
            print(f"[info] Pydantic AI web UI unavailable ({exc}); using the built-in chat interface.")
        else:
            import uvicorn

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


_CHAT_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>ReuseCode</title>
<style>
  :root { color-scheme: light dark; }
  body { font-family: ui-sans-serif, system-ui, sans-serif; margin: 0; padding: 2rem; max-width: 60rem; margin-inline: auto; }
  h1 { font-size: 1.4rem; }
  textarea { width: 100%; min-height: 4.5rem; padding: .6rem; font: inherit; }
  input { width: 100%; padding: .6rem; font: inherit; margin: .5rem 0; }
  button { margin-top: .6rem; padding: .5rem 1rem; font: inherit; cursor: pointer; }
  pre { white-space: pre-wrap; background: rgba(127,127,127,.12); padding: 1rem; border-radius: .5rem; max-height: 70vh; overflow: auto; }
  .muted { opacity: .7; font-size: .9rem; }
</style>
</head>
<body>
  <h1>ReuseCode</h1>
  <p class="muted">Discover before you generate. Describe a software idea and ReuseCode will search for existing
  implementations, evaluate them with evidence, and recommend USE / FORK / COMBINE / BUILD.</p>
  <input id="token" type="password" autocomplete="off" placeholder="API bearer token" />
  <textarea id="idea" placeholder="Offline-first school management system for a single school, built with Python and SQLite. Needs student registration, role-based access control and academic reporting."></textarea>
  <button id="go">Find reusable software</button>
  <pre id="out">Ready.</pre>
<script>
  const out = document.getElementById('out');
  const btn = document.getElementById('go');
  btn.onclick = async () => {
    btn.disabled = true;
    out.textContent = '';
    const log = (line) => { out.textContent += line + '\n'; out.scrollTop = out.scrollHeight; };
    log('Running discovery, inspection and evaluation...');
    try {
      const resp = await fetch('/api/chat', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': 'Bearer ' + document.getElementById('token').value,
        },
        body: JSON.stringify({ idea: document.getElementById('idea').value, implement: true }),
      });
      if (!resp.ok) {
        log('Request failed (' + resp.status + '): ' + await resp.text());
        return;
      }
      const reader = resp.body.getReader();
      const dec = new TextDecoder();
      let buf = '';
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let idx;
        while ((idx = buf.indexOf('\n\n')) >= 0) {
          const chunk = buf.slice(0, idx); buf = buf.slice(idx + 2);
          for (const line of chunk.split('\n')) {
            if (!line.startsWith('data: ')) continue;
            const ev = JSON.parse(line.slice(6));
            if (ev.stage === 'done') {
              log('\n' + (ev.summary || JSON.stringify(ev)));
            } else if (ev.stage === 'error') {
              log('\nError: ' + ev.message);
            } else {
              log(`[${ev.stage}] ${ev.message}`);
            }
          }
        }
      }
    } catch (err) {
      log('Error: ' + err);
    } finally {
      btn.disabled = false;
    }
  };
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
        from .sprites import SpritesError
        from .connectors.github import ConnectorError

        if isinstance(exc, (SpritesError, ConnectorError)):
            print(f"error: {exc}", file=sys.stderr)
            return 1
        raise


def main() -> int:  # pragma: no cover - thin wrapper
    return cli()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
