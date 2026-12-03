"""End-to-end pipeline: discover -> evaluate -> plan -> fork & adapt."""

from __future__ import annotations

from pathlib import Path

from reusecode.agent import parse_pytest_counts

from .conftest import IDEA


async def test_full_pipeline_forks_and_adapts(agent):
    report = await agent.run(IDEA)

    # Connector was verified and discovery produced real candidates.
    assert report.connector_status["reachable"] is True
    assert report.discovery.candidates
    assert report.discovery.queries

    # Evaluation ran against the SAME requirements for every shortlisted repo.
    assert report.evaluations
    feature_names = {f.name for f in report.spec.features}
    for evaluation in report.evaluations:
        assert {fit.feature_name for fit in evaluation.feature_breakdown} == feature_names

    # The recommended foundation is the runnable stdlib+SQLite project, with a Fork verdict.
    assert report.plan is not None
    assert report.plan.recommended_verdict == "Fork"
    assert report.plan.recommended_repository == "schoolflow/schoolflow"
    assert "Academic reporting" in report.plan.missing_features

    # The very same discipline the plan requires: never implement without evidence,
    # and the fork-and-adapt produced a working, tested result.
    implementation = report.implementation
    assert implementation is not None
    assert implementation.repository == "schoolflow/schoolflow"
    assert implementation.working_result
    assert implementation.build_success
    assert implementation.tests_failed == 0
    assert implementation.tests_passed >= 1
    assert implementation.files_changed
    assert implementation.lines_added > 0

    # The plan file and the fork's new source both exist on disk.
    assert report.plan_path and Path(report.plan_path).is_file()
    clone_root = Path(report.artifacts["clone"])
    for relative in implementation.files_changed:
        assert (clone_root / relative).is_file()

    # Metrics come from instrumentation, not from the schemas.
    metrics = report.metrics
    assert metrics is not None
    assert metrics.mode == "reusecode"
    assert metrics.working_result is True
    assert metrics.lines_of_code_written == implementation.lines_added


async def test_build_verdict_scaffolds_a_working_project(agent):
    """A novel idea with no reusable repository still yields a verified project."""
    report = await agent.run("Help me build a simple portfolio website")

    assert report.plan is not None
    assert report.plan.recommended_verdict == "Build"

    implementation = report.implementation
    assert implementation is not None
    assert implementation.repository == "(new project)"
    assert implementation.working_result
    assert implementation.build_success
    assert implementation.tests_failed == 0
    assert implementation.tests_passed >= 1
    assert implementation.files_changed

    clone_root = Path(report.artifacts["clone"])
    for relative in implementation.files_changed:
        assert (clone_root / relative).is_file()
    assert report.metrics is not None
    assert report.metrics.working_result is True
    assert report.metrics.reused_lines_of_code == 0


async def test_plan_only_run_skips_implementation(agent):
    report = await agent.run(IDEA, implement=False)
    assert report.plan is not None
    assert report.plan.recommended_verdict == "Fork"
    assert report.implementation is None
    assert report.plan_path and Path(report.plan_path).is_file()


async def test_run_persists_memory_and_plan(agent, workspace):
    await agent.run(IDEA, implement=False)

    assert (workspace.root / "REUSE_PLAN.md").is_file()
    assert (workspace.analysis_dir / "requirements.json").is_file()
    assert (workspace.analysis_dir / "candidates.json").is_file()
    assert list(workspace.evaluations_dir.glob("*.json")), "evaluations were not persisted"
    assert list(workspace.ideas_dir.glob("*.json")), "idea was not persisted"
    assert list(workspace.repositories_dir.glob("*.json")), "repository snapshots were not cached"


async def test_baseline_comparison_reads_recorded_metrics(agent):
    report = await agent.run(IDEA, implement=False)
    comparison = agent.baseline_comparison(report.spec.title)

    assert comparison.reusecode is not None
    assert comparison.reusecode.mode == "reusecode"
    # No from-scratch run has been recorded, so we must not invent one.
    assert comparison.from_scratch is None
    assert comparison.time_to_working_result()["from_scratch"] is None


def test_parse_pytest_counts_extracts_totals():
    passed, failed = parse_pytest_counts("6 passed, 1 failed, 2 errors in 0.10s")
    assert passed == 6
    assert failed == 3


def test_parse_pytest_counts_handles_missing_summary():
    assert parse_pytest_counts("no tests ran") == (0, 0)


def test_define_requirements_is_reused_by_resolve_spec(agent):
    spec = agent.define_requirements(
        "build a notes app",
        title="Notes",
        features=[{"name": "Markdown editing", "priority": "critical"}],
    )
    assert agent.resolve_spec("build a notes app") is spec
    assert agent.resolve_spec("build a notes app").features[0].name == "Markdown editing"
