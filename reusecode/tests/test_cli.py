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


def test_trim_history_json_drops_oldest_pairs():
    from reusecode.main import _trim_history_json

    msgs = []
    for i in range(10):
        msgs.append({"kind": "request", "parts": [{"part_kind": "user-prompt", "content": f"q{i}"}]})
        msgs.append({"kind": "response", "parts": [{"part_kind": "text", "content": f"a{i}"}]})
    raw = json.dumps(msgs)
    trimmed = json.loads(_trim_history_json(raw, max_messages=6, max_chars=10**9))
    assert len(trimmed) == 6
    # Pairs stay intact: first kept message must be a request.
    assert trimmed[0]["kind"] == "request"


def test_trim_history_json_respects_char_budget():
    from reusecode.main import _trim_history_json

    msgs = [
        {"kind": "request", "parts": [{"part_kind": "user-prompt", "content": "x" * 500}]},
        {"kind": "response", "parts": [{"part_kind": "text", "content": "y" * 500}]},
        {"kind": "request", "parts": [{"part_kind": "user-prompt", "content": "z"}]},
        {"kind": "response", "parts": [{"part_kind": "text", "content": "w"}]},
    ]
    trimmed = json.loads(_trim_history_json(json.dumps(msgs), max_messages=80, max_chars=900))
    assert len(trimmed) == 2
    assert trimmed[0]["parts"][0]["content"] == "z"


def test_trim_history_json_passthrough():
    from reusecode.main import _trim_history_json

    assert _trim_history_json("not json", 10, 10) == "not json"
    small = '[{"kind":"request","parts":[]}]'
    assert _trim_history_json(small, 10, 10**9) == small


def test_update_session_index_upserts(tmp_path, monkeypatch):
    from reusecode.main import _session_index_path, _update_session_index

    monkeypatch.setenv("REUSECODE_ROOT", str(tmp_path / "chats" / "s1"))
    _update_session_index("s1", "first title")
    _update_session_index("s1", "later message")
    _update_session_index("s2", "other chat")

    index = _session_index_path()
    assert index == tmp_path / "chats" / "_index.jsonl"
    entries = {json.loads(line)["id"]: json.loads(line) for line in index.read_text().splitlines()}
    assert entries["s1"]["title"] == "first title"  # first title wins
    assert "updated" in entries["s1"] and "updated" in entries["s2"]
