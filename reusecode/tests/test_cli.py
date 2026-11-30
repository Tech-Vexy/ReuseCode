"""CLI entrypoints exercised offline against the bundled fixtures."""

from __future__ import annotations

import asyncio
import json

from reusecode.main import cli, format_report
from reusecode.sprites import SpriteInfo

from .conftest import IDEA


def _offline_env(monkeypatch, root):
    # Pre-register so monkeypatch restores these when the test ends (the CLI
    # also writes them into os.environ, which would otherwise leak).
    monkeypatch.setenv("REUSECODE_OFFLINE", "1")
    monkeypatch.setenv("REUSECODE_ROOT", str(root))
    monkeypatch.delenv("REUSECODE_GITHUB_GATEWAY_URL", raising=False)
    monkeypatch.delenv("REUSECODE_GITHUB_TOKEN", raising=False)


def test_cli_run_offline_writes_plan(tmp_path, monkeypatch, capsys):
    root = tmp_path / "work"
    _offline_env(monkeypatch, root)

    rc = cli(["run", IDEA, "--offline", "--root", str(root)])

    assert rc == 0
    out = capsys.readouterr().out
    assert "RECOMMENDATION: Fork" in out
    assert "schoolflow/schoolflow" in out
    assert "working result: True" in out
    assert (root / "REUSE_PLAN.md").is_file()


def test_cli_run_no_implement_skips_fork(tmp_path, monkeypatch, capsys):
    root = tmp_path / "work"
    _offline_env(monkeypatch, root)

    rc = cli(["run", IDEA, "--offline", "--no-implement", "--root", str(root)])

    assert rc == 0
    out = capsys.readouterr().out
    assert "RECOMMENDATION: Fork" in out
    assert "Implementation (fork & adapt)" not in out


def test_cli_run_json_emits_full_report(tmp_path, monkeypatch, capsys):
    root = tmp_path / "work"
    _offline_env(monkeypatch, root)

    rc = cli(["run", IDEA, "--offline", "--no-implement", "--root", str(root), "--json"])

    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["plan"]["recommended_verdict"] == "Fork"
    assert payload["discovery"]["shortlist"]


def test_cli_verify_offline_reports_reachable(monkeypatch, capsys):
    monkeypatch.setenv("REUSECODE_OFFLINE", "1")
    rc = cli(["verify", "--offline"])
    assert rc == 0
    status = json.loads(capsys.readouterr().out)
    assert status["reachable"] is True
    assert status["backend"] == "fixtures"


def test_format_report_renders_summary(agent):
    import asyncio

    report = asyncio.run(agent.run(IDEA))
    text = format_report(report)
    assert "ReuseCode report" in text
    assert "RECOMMENDATION: Fork" in text
    assert "Implementation (fork & adapt)" in text
    assert "Plan written to:" in text


def test_cli_sprite_ensure_closes_client_in_same_loop(monkeypatch, capsys):
    loops = []

    class FakeSpritesClient:
        _token = "test-token"

        async def ensure_sprite(self, name, public_url=False):
            loops.append(asyncio.get_running_loop())
            return SpriteInfo(name=name, status="cold")

        async def aclose(self):
            loops.append(asyncio.get_running_loop())

    monkeypatch.setattr("reusecode.main._sprites_client", lambda: FakeSpritesClient())

    rc = cli(["sprite", "ensure", "--name", "reusecode"])

    assert rc == 0
    assert len(loops) == 2
    assert loops[0] is loops[1]
    assert json.loads(capsys.readouterr().out)["name"] == "reusecode"
