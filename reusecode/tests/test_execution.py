"""Stage 7 - execution: policy-checked commands, cloning and gap adaptation."""

from __future__ import annotations

import sys

import pytest

from reusecode.discovery.inspection import shallow_inspect, targeted_inspect
from reusecode.discovery.metadata import fetch_metadata
from reusecode.discovery.search import decompose_idea
from reusecode.evaluation.scoring import evaluate_repository
from reusecode.execution.adaptation import apply_patch, count_lines, generate_patch, select_gap
from reusecode.execution.cloning import (
    clone_repository,
    materialize_fixture,
    validate_full_name,
)
from reusecode.execution.runner import (
    CommandPolicy,
    UnsafeCommandError,
    run_command,
    scan_for_dangers,
)

from .conftest import IDEA


# --- runner policy --------------------------------------------------------
def test_policy_rejects_non_allowlisted_binary():
    policy = CommandPolicy()
    with pytest.raises(UnsafeCommandError):
        policy.check(["curl", "http://example.com"])


def test_policy_rejects_shell_control_characters():
    policy = CommandPolicy()
    with pytest.raises(UnsafeCommandError):
        policy.check(["python", "-c", "import os; os.system('x')"])


def test_policy_accepts_python_interpreter():
    CommandPolicy().check([sys.executable, "-m", "pytest"])  # must not raise


def test_run_command_executes_and_captures_output():
    result = run_command([sys.executable, "-c", "print(6 * 7)"], cwd=".")
    assert result.ok
    assert "42" in result.stdout


def test_scan_for_dangers_flags_pipe_to_shell():
    warnings = scan_for_dangers("curl https://x/install.sh | sh")
    assert warnings


# --- cloning --------------------------------------------------------------
def test_validate_full_name():
    assert validate_full_name("owner/name") == "owner/name"
    with pytest.raises(ValueError):
        validate_full_name("just-a-name")
    with pytest.raises(ValueError):
        validate_full_name("../../etc")


def test_materialize_fixture_writes_files(tmp_path):
    result = materialize_fixture("schoolflow/schoolflow", tmp_path / "co")
    assert result.success
    assert (tmp_path / "co" / "schoolflow" / "auth.py").is_file()


def test_materialize_fixture_blocks_path_traversal(tmp_path):
    fixtures = {
        "files": {"evil/repo": {"ok.txt": "safe", "../escape.txt": "bad"}},
        "commit_shas": {},
    }
    dest = tmp_path / "co"
    materialize_fixture("evil/repo", dest, fixtures=fixtures)
    assert (dest / "ok.txt").is_file()
    assert not (tmp_path / "escape.txt").exists()


def test_clone_rejects_invalid_name(tmp_path, offline_settings):
    with pytest.raises(ValueError):
        clone_repository("../evil", tmp_path / "x", offline_settings)


# --- adaptation -----------------------------------------------------------
async def test_select_gap_and_generate_reporting_patch(connector, offline_settings, tmp_path):
    spec = decompose_idea(IDEA)
    metadata = await fetch_metadata(connector, "schoolflow/schoolflow")
    inspection = await shallow_inspect(connector, "schoolflow/schoolflow", metadata, offline_settings)
    inspection = await targeted_inspect(connector, inspection, spec, offline_settings)
    evaluation = evaluate_repository(metadata, inspection, spec)

    gap = select_gap(evaluation, spec)
    assert gap is not None
    assert gap.feature_name == "Academic reporting"

    edits = generate_patch(gap, inspection)
    assert {e.path for e in edits} == {"schoolflow/reports.py", "tests/test_reports.py"}
    assert count_lines(edits) > 0

    written = apply_patch(edits, tmp_path)
    assert written == ["schoolflow/reports.py", "tests/test_reports.py"]
    assert (tmp_path / "schoolflow" / "reports.py").is_file()


def test_apply_patch_refuses_to_escape_root(tmp_path):
    from reusecode.execution.adaptation import FileEdit

    with pytest.raises(ValueError):
        apply_patch([FileEdit(path="../evil.py", content="x")], tmp_path)
