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
    agent = ReuseCodeAgent()
    status = asyncio.run(agent.verify_connector())
    print(json.dumps(status.model_dump(), indent=2))
    asyncio.run(agent.aclose())
    if not status.reachable:
        print("\nConnector is not reachable. Configure REUSECODE_GITHUB_GATEWAY_URL or run with --offline.", file=sys.stderr)
        return 1
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    agent = ReuseCodeAgent()
    report = asyncio.run(agent.run(args.idea, implement=not args.no_implement))
    if args.json:
        print(report.model_dump_json(indent=2))
    else:
        print(format_report(report))
    asyncio.run(agent.aclose())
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


def _serve_deterministic(host: str, port: int) -> int:
    """A dependency-free chat interface backed by the deterministic pipeline."""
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
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/api/chat":
                self._send(404, b"not found", "text/plain")
                return
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length) or b"{}")
            idea = str(payload.get("idea", "")).strip()
            if not idea:
                self._send(400, b'{"error":"idea is required"}', "application/json")
                return
            agent = ReuseCodeAgent()
            try:
                report = asyncio.run(agent.run(idea, implement=bool(payload.get("implement", True))))
                body = json.dumps(
                    {"summary": format_report(report), "plan_path": report.plan_path},
                    default=str,
                ).encode("utf-8")
                self._send(200, body, "application/json")
            finally:
                asyncio.run(agent.aclose())

        def log_message(self, *args: object) -> None:  # keep the console quiet
            return

    server = ThreadingHTTPServer((host, port), Handler)
    print(f"ReuseCode chat running at http://{host}:{port} (Ctrl+C to stop)")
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
  button { margin-top: .6rem; padding: .5rem 1rem; font: inherit; cursor: pointer; }
  pre { white-space: pre-wrap; background: rgba(127,127,127,.12); padding: 1rem; border-radius: .5rem; }
  .muted { opacity: .7; font-size: .9rem; }
</style>
</head>
<body>
  <h1>ReuseCode</h1>
  <p class="muted">Discover before you generate. Describe a software idea and ReuseCode will search for existing
  implementations, evaluate them with evidence, and recommend USE / FORK / COMBINE / BUILD.</p>
  <textarea id="idea" placeholder="Offline-first school management system for a single school, built with Python and SQLite. Needs student registration, role-based access control and academic reporting."></textarea>
  <button id="go">Find reusable software</button>
  <pre id="out">Ready.</pre>
<script>
  const out = document.getElementById('out');
  document.getElementById('go').onclick = async () => {
    out.textContent = 'Running discovery, inspection and evaluation...';
    try {
      const resp = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ idea: document.getElementById('idea').value, implement: true }),
      });
      const data = await resp.json();
      out.textContent = data.summary || data.error || JSON.stringify(data, null, 2);
    } catch (err) {
      out.textContent = 'Error: ' + err;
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
    return parser


def cli(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    _configure_env(args)
    return int(args.func(args))


def main() -> int:  # pragma: no cover - thin wrapper
    return cli()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
