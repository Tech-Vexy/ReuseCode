"""Baseline experiment harness: from-scratch control vs ReuseCode.

Everything here runs offline against the bundled fixtures and the deterministic
from-scratch generator, so the suite needs no network and no credentials.
"""

from __future__ import annotations

from reusecode.baseline import (
    SAMPLE_IDEAS,
    ExperimentResult,
    render_experiment_markdown,
    run_experiment,
)
from reusecode.baseline.experiment import (
    AcceptanceOutcome,
    measure_checkout,
    run_from_scratch,
)
from reusecode.baseline.from_scratch import _template_for, generate_from_scratch
from reusecode.baseline.report import compact_summary
from reusecode.config import WorkspacePaths
from reusecode.discovery.search import decompose_idea
from reusecode.schemas import BaselineComparison, FeatureRequirement, IdeaSpec, RunMetrics

STRONG_IDEA = SAMPLE_IDEAS[0][1]


# ---------------------------------------------------------------------------
# from_scratch generator
# ---------------------------------------------------------------------------
def test_template_dispatch_maps_known_requirements():
    assert _template_for("Student registration")[0] == "students"
    assert _template_for("Role-based access control")[0] == "rbac"
    assert _template_for("Academic reporting")[0] == "reports"
    assert _template_for("Offline-first support")[0] == "offline"


def test_generate_from_scratch_writes_real_modules(tmp_path):
    spec = decompose_idea(STRONG_IDEA)
    project = generate_from_scratch(spec, tmp_path)

    assert project.lines_written > 0
    assert len(project.modules) == len(spec.features)
    assert (tmp_path / "app" / "__init__.py").is_file()
    assert (tmp_path / "conftest.py").is_file()
    for module in project.modules:
        # every requirement gets both an implementation and a test
        assert (tmp_path / "app" / f"{module}.py").is_file()
        assert (tmp_path / "tests" / f"test_{module}.py").is_file()


def test_generate_from_scratch_falls_back_to_a_generic_module(tmp_path):
    spec = IdeaSpec(
        raw_idea="A ledger of blockchain transactions.",
        features=[FeatureRequirement(name="Blockchain ledger", priority="high")],
    )
    project = generate_from_scratch(spec, tmp_path)

    assert project.modules == ["blockchain_ledger"]
    assert (tmp_path / "app" / "blockchain_ledger.py").is_file()
    assert (tmp_path / "tests" / "test_blockchain_ledger.py").is_file()


# ---------------------------------------------------------------------------
# identical acceptance procedure
# ---------------------------------------------------------------------------
def test_measure_checkout_runs_the_generated_tests(tmp_path, offline_settings):
    spec = decompose_idea(STRONG_IDEA)
    generate_from_scratch(spec, tmp_path)

    outcome = measure_checkout(tmp_path, spec, offline_settings)

    assert outcome.checkout == str(tmp_path)
    assert outcome.build_success is True
    assert outcome.tests_passed > 0
    assert outcome.tests_failed == 0
    assert outcome.working_result is True
    # coverage is measured from the checkouts' own source, not invented
    assert 0 < outcome.feature_coverage_ratio <= 1.0


def test_measure_checkout_of_a_missing_dir_is_not_working(tmp_path, offline_settings):
    spec = decompose_idea(STRONG_IDEA)
    outcome = measure_checkout(tmp_path / "does-not-exist", spec, offline_settings)
    assert outcome.working_result is False


def test_run_from_scratch_records_measured_metrics(tmp_path, offline_settings):
    spec = decompose_idea(STRONG_IDEA)
    paths = WorkspacePaths(root=tmp_path / "work")
    paths.ensure()

    metrics, outcome = run_from_scratch(spec, offline_settings, paths)

    assert metrics.mode == "from_scratch"
    assert metrics.lines_of_code_written > 0
    assert metrics.reused_lines_of_code == 0  # the control never reuses anything
    assert metrics.working_result is True
    assert outcome.working_result is True
    # the metrics are persisted, not only returned
    assert list((paths.memory_dir / "metrics").glob("*from_scratch*.json"))


# ---------------------------------------------------------------------------
# both arms, same idea
# ---------------------------------------------------------------------------
async def test_run_experiment_measures_both_arms(tmp_path, offline_settings):
    paths = WorkspacePaths(root=tmp_path / "work")
    key, idea = SAMPLE_IDEAS[0]

    result = await run_experiment(idea, key=key, settings=offline_settings, paths=paths)

    assert result.key == key
    assert result.idea_title
    # the experimental arm reached the documented Fork verdict for this idea
    assert result.reusecode_verdict == "Fork"
    assert result.reusecode_foundation == "schoolflow/schoolflow"

    # both arms were accepted with the identical procedure
    assert result.from_scratch_acceptance.working_result is True
    assert result.reusecode_acceptance.build_success is True
    assert 0 < result.from_scratch_acceptance.feature_coverage_ratio <= 1.0
    assert 0 < result.reusecode_acceptance.feature_coverage_ratio <= 1.0

    # metrics are labelled with their arm and only the experimental arm reuses
    assert result.from_scratch.mode == "from_scratch"
    assert result.reusecode.mode == "reusecode"
    assert result.from_scratch.reused_lines_of_code == 0
    assert result.reusecode.reused_lines_of_code > 0
    assert result.reusecode.working_result is True

    # the comparison is assembled from the same two metric records
    assert result.comparison.from_scratch == result.from_scratch
    assert result.comparison.reusecode == result.reusecode


# ---------------------------------------------------------------------------
# reporting - measured deltas only, honest when an arm failed
# ---------------------------------------------------------------------------
def _result(key: str, *, fs_working: bool, rc_working: bool) -> ExperimentResult:
    fs = RunMetrics(
        idea_title="Demo",
        mode="from_scratch",
        lines_of_code_written=100,
        build_success=fs_working,
        tests_passed=3 if fs_working else 0,
        working_result=fs_working,
    )
    rc = RunMetrics(
        idea_title="Demo",
        mode="reusecode",
        lines_of_code_written=10,
        reused_lines_of_code=150,
        build_success=rc_working,
        tests_passed=5 if rc_working else 0,
        working_result=rc_working,
    )
    return ExperimentResult(
        key=key,
        idea="demo idea",
        idea_title="Demo",
        reusecode_verdict="Fork",
        reusecode_foundation="x/y",
        from_scratch=fs,
        reusecode=rc,
        from_scratch_acceptance=AcceptanceOutcome(
            checkout="/fs",
            build_success=fs_working,
            tests_passed=3 if fs_working else 0,
            working_result=fs_working,
            feature_coverage_ratio=0.5,
        ),
        reusecode_acceptance=AcceptanceOutcome(
            checkout="/rc",
            build_success=rc_working,
            tests_passed=5 if rc_working else 0,
            working_result=rc_working,
            feature_coverage_ratio=0.8,
        ),
        comparison=BaselineComparison(idea_title="Demo", from_scratch=fs, reusecode=rc),
    )


def test_markdown_reports_measured_delta_when_both_work():
    markdown = render_experiment_markdown([_result("demo", fs_working=True, rc_working=True)])

    assert "ReuseCode baseline experiment" in markdown
    assert "measured, not estimated" in markdown
    assert "Control arm note" in markdown
    assert "## demo: Demo" in markdown
    # 100 -> 10 lines while reaching a working result
    assert "90" in markdown and "fewer lines" in markdown


def test_markdown_is_honest_when_reusecode_did_not_work():
    markdown = render_experiment_markdown([_result("demo", fs_working=True, rc_working=False)])
    assert "did **not** produce a working result" in markdown


def test_compact_summary_lists_both_arms():
    summary = compact_summary([_result("demo", fs_working=True, rc_working=True)])
    assert "demo" in summary
    assert "from-scratch" in summary
    assert "working=yes" in summary
