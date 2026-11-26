"""Stage 5/6 - scoring and verdict generation."""

from __future__ import annotations

from reusecode.discovery.inspection import shallow_inspect, targeted_inspect
from reusecode.discovery.metadata import fetch_metadata
from reusecode.discovery.search import decompose_idea
from reusecode.evaluation.scoring import (
    choose_recommendation,
    evaluate_repository,
    weighted_coverage,
)

from .conftest import IDEA


async def _evaluate(connector, settings, full_name, spec):
    metadata = await fetch_metadata(connector, full_name)
    inspection = await shallow_inspect(connector, full_name, metadata, settings)
    inspection = await targeted_inspect(connector, inspection, spec, settings)
    return evaluate_repository(metadata, inspection, spec)


async def test_schoolflow_is_a_fork_candidate(connector, offline_settings):
    spec = decompose_idea(IDEA)
    evaluation = await _evaluate(connector, offline_settings, "schoolflow/schoolflow", spec)

    assert evaluation.verdict == "Fork"
    assert 0 < evaluation.score <= 100
    assert evaluation.license_spdx == "MIT"
    # coverage is measured, not invented, and is not full because reporting is missing
    assert 0 < weighted_coverage(evaluation, spec) < 0.85
    missing = {f.feature_name for f in evaluation.feature_breakdown if f.status == "Missing"}
    assert "Academic reporting" in missing


async def test_awesome_list_verdicts_build(connector, offline_settings):
    spec = decompose_idea(IDEA)
    evaluation = await _evaluate(connector, offline_settings, "awesome/awesome-school-management", spec)

    assert evaluation.verdict == "Build"
    assert weighted_coverage(evaluation, spec) == 0.0
    assert not any(f.status == "Covered" for f in evaluation.feature_breakdown)


async def test_choose_recommendation_picks_highest_scoring_fork(connector, offline_settings):
    spec = decompose_idea(IDEA)
    schoolflow = await _evaluate(connector, offline_settings, "schoolflow/schoolflow", spec)
    awesome = await _evaluate(connector, offline_settings, "awesome/awesome-school-management", spec)

    best, verdict, rationale = choose_recommendation(
        [schoolflow, awesome], spec, discovery_adequate=True
    )
    assert best is schoolflow
    assert verdict == "Fork"
    assert rationale


def test_choose_recommendation_honours_inadequate_discovery(connector, offline_settings):
    spec = decompose_idea(IDEA)
    best, verdict, _ = choose_recommendation([], spec, discovery_adequate=False)
    assert best is None
    assert verdict == "InsufficientEvidence"
