"""Baseline experiment orchestration.

Runs two arms for the *same* idea and the *same* requirements:

* **from_scratch** - the deterministic offline control (no discovery, no reuse).
* **reusecode** - the real agent: discover -> evaluate -> plan -> fork & adapt.

Both arms are measured with the identical procedure: run the checkout's own test
suite and compute priority-weighted feature coverage with the same evidence
classifier used during evaluation. Only measured values are recorded - never
estimates (the plan is explicit about this).

The live "from scratch" control would be an LLM writing new code; see
:mod:`reusecode.baseline.from_scratch` for how that is represented offline.
"""

from __future__ import annotations

import sys
from pathlib import Path

from pydantic import BaseModel

from ..agent import ReuseCodeAgent, parse_pytest_counts
from ..config import Settings, WorkspacePaths
from ..discovery.inspection import shallow_inspect_local, _looks_like_test
from ..discovery.search import decompose_idea
from ..evaluation.evidence import classify_features
from ..evaluation.scoring import weighted_coverage
from ..execution.cloning import reset_dir
from ..execution.runner import CommandPolicy, run_command
from ..memory.store import MemoryStore
from ..schemas import (
    BaselineComparison,
    IdeaSpec,
    RepoEvaluation,
    RepoMetadata,
    RunMetrics,
    VerdictType,
)
from .from_scratch import generate_from_scratch

__all__ = [
    "SAMPLE_IDEAS",
    "AcceptanceOutcome",
    "ExperimentResult",
    "measure_checkout",
    "run_from_scratch",
    "run_experiment",
    "run_all",
]


# Two sample ideas per the plan: one with a strong existing foundation, one where
# existing implementations are fragmented or unsuitable.
SAMPLE_IDEAS: tuple[tuple[str, str], ...] = (
    (
        "strong-foundation",
        "Offline-first school management system for a single school, built with Python "
        "and SQLite. Needs student registration, role-based access control and academic reporting.",
    ),
    (
        "fragmented",
        "Real-time collaborative project tracker with CRDT data synchronisation, a GraphQL "
        "API surface, a live dashboard, notifications, and offline-first support.",
    ),
)


class AcceptanceOutcome(BaseModel):
    """The identical acceptance measurement applied to both arms."""

    checkout: str
    build_success: bool = False
    tests_passed: int = 0
    tests_failed: int = 0
    feature_coverage_ratio: float = 0.0
    working_result: bool = False


class ExperimentResult(BaseModel):
    """One idea, measured through both arms."""

    key: str
    idea: str
    idea_title: str
    reusecode_verdict: VerdictType
    reusecode_foundation: str | None = None
    from_scratch: RunMetrics
    reusecode: RunMetrics
    from_scratch_acceptance: AcceptanceOutcome
    reusecode_acceptance: AcceptanceOutcome
    comparison: BaselineComparison


def _local_metadata(dest: Path) -> RepoMetadata:
    return RepoMetadata(full_name=f"local/{dest.name}", url="", default_branch="main")


def _local_inspection(dest: Path, settings: Settings):
    """Shallow-inspect an on-disk checkout and read source/test files for evidence."""
    inspection = shallow_inspect_local(dest, _local_metadata(dest), settings)
    for f in inspection.tree:
        if f.kind != "file" or not f.path.lower().endswith(".py"):
            continue
        snippet = (dest / f.path).read_text(errors="replace")
        if len(snippet) > settings.max_file_bytes:
            snippet = snippet[: settings.max_file_bytes]
        inspection.source_snippets[f.path] = snippet
        if _looks_like_test(f.path.lower()):
            inspection.test_files.append(f.path)
    return inspection


def _feature_coverage(dest: Path, spec: IdeaSpec, settings: Settings) -> float:
    inspection = _local_inspection(dest, settings)
    fits = classify_features(spec, inspection)
    evaluation = RepoEvaluation(full_name=inspection.full_name, url="", feature_breakdown=fits)
    return weighted_coverage(evaluation, spec)


def measure_checkout(dest: Path, spec: IdeaSpec, settings: Settings, *, run_tests: bool = True) -> AcceptanceOutcome:
    """Apply the identical acceptance procedure to a checkout directory."""
    outcome = AcceptanceOutcome(checkout=str(dest))
    if not dest.exists():
        return outcome

    if run_tests:
        result = run_command(
            [sys.executable, "-m", "pytest", "-q"],
            dest,
            policy=CommandPolicy(timeout=settings.command_timeout),
        )
        outcome.tests_passed, outcome.tests_failed = parse_pytest_counts(result.stdout + result.stderr)
        outcome.build_success = bool(result.ok)

    outcome.feature_coverage_ratio = _feature_coverage(dest, spec, settings)
    outcome.working_result = bool(
        outcome.build_success and outcome.tests_failed == 0 and outcome.tests_passed > 0
    )
    return outcome


def run_from_scratch(
    spec: IdeaSpec,
    settings: Settings,
    paths: WorkspacePaths,
    *,
    dest: Path | None = None,
    store: MemoryStore | None = None,
) -> tuple[RunMetrics, AcceptanceOutcome]:
    """Execute the deterministic control arm and record its measured metrics."""
    from ..instrumentation import Stopwatch

    dest = dest or (paths.project_dir / "from-scratch")
    if dest.exists():
        reset_dir(dest)
    dest.mkdir(parents=True, exist_ok=True)

    with Stopwatch() as watch:
        project = generate_from_scratch(spec, dest)
        outcome = measure_checkout(dest, spec, settings)

    metrics = RunMetrics(
        idea_title=spec.title,
        mode="from_scratch",
        input_tokens=0,
        output_tokens=0,
        wall_clock_seconds=round(watch.elapsed, 2),
        lines_of_code_written=project.lines_written,
        reused_lines_of_code=0,
        build_success=outcome.build_success,
        tests_passed=outcome.tests_passed,
        tests_failed=outcome.tests_failed,
        working_result=outcome.working_result,
    )
    (store or MemoryStore(paths)).record_metrics(metrics)
    return metrics, outcome


async def run_experiment(
    idea: str,
    *,
    key: str = "idea",
    settings: Settings | None = None,
    paths: WorkspacePaths | None = None,
    agent: ReuseCodeAgent | None = None,
) -> ExperimentResult:
    """Run both arms for one idea and return the assembled comparison."""
    settings = settings or Settings.from_env()
    paths = paths or WorkspacePaths()
    paths.ensure()
    store = MemoryStore(paths)

    owns_agent = agent is None
    agent = agent or ReuseCodeAgent(settings=settings, paths=paths, store=store)
    try:
        if paths.clone_dir.exists():
            reset_dir(paths.clone_dir)
        report = await agent.run(idea, implement=True)
    finally:
        if owns_agent:
            await agent.aclose()

    reusecode_metrics = report.metrics or RunMetrics(idea_title=report.spec.title, mode="reusecode")
    reusecode_acceptance = measure_checkout(paths.clone_dir, report.spec, settings)

    from_scratch_metrics, from_scratch_acceptance = run_from_scratch(
        report.spec, settings, paths, store=store
    )

    return ExperimentResult(
        key=key,
        idea=idea,
        idea_title=report.spec.title,
        reusecode_verdict=report.plan.recommended_verdict if report.plan else "InsufficientEvidence",
        reusecode_foundation=report.plan.recommended_repository if report.plan else None,
        from_scratch=from_scratch_metrics,
        reusecode=reusecode_metrics,
        from_scratch_acceptance=from_scratch_acceptance,
        reusecode_acceptance=reusecode_acceptance,
        comparison=BaselineComparison(
            idea_title=report.spec.title,
            from_scratch=from_scratch_metrics,
            reusecode=reusecode_metrics,
        ),
    )


async def run_all(
    *,
    settings: Settings | None = None,
    paths: WorkspacePaths | None = None,
) -> list[ExperimentResult]:
    """Run the baseline experiment over the two sample ideas."""
    settings = settings or Settings.from_env()
    paths = paths or WorkspacePaths()
    results: list[ExperimentResult] = []
    for key, idea in SAMPLE_IDEAS:
        results.append(await run_experiment(idea, key=key, settings=settings, paths=paths))
    return results
