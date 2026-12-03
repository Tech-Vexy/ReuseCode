"""Stage 1 - idea understanding (requirement decomposition)."""

from __future__ import annotations

from reusecode.discovery.search import apply_requirements, decompose_idea, generate_queries
from reusecode.schemas import FeatureRequirement

from .conftest import IDEA


def test_decompose_extracts_prioritised_features():
    spec = decompose_idea(IDEA)
    by_name = {f.name: f.priority for f in spec.features}

    assert by_name["Student registration"] == "critical"
    assert by_name["Role-based access control"] == "critical"
    assert by_name["Academic reporting"] == "high"
    assert by_name["Offline operation"] == "high"
    assert len(spec.critical_features()) == 2


def test_decompose_extracts_stack_and_constraints():
    spec = decompose_idea(IDEA)
    stack = [s.lower() for s in spec.preferred_stack]
    assert "python" in stack
    assert "sqlite" in stack
    assert "Offline support" in spec.constraints


def test_decompose_always_yields_at_least_one_feature():
    spec = decompose_idea("a tool that does something vague")
    assert spec.features
    assert spec.title


def test_decompose_portfolio_uses_domain_language_not_placeholder():
    spec = decompose_idea("Help me build a simple portfolio website")
    names = [f.name.lower() for f in spec.features]
    assert any("portfolio" in n for n in names)
    assert all(n != "core domain functionality" for n in names)
    assert any("portfolio" in q and "website" in q for q in spec.search_queries)


def test_decompose_habit_tracker_anchors_on_domain_and_capabilities():
    spec = decompose_idea(
        "A habit tracker with streaks, reminders and a weekly review dashboard, in React"
    )
    names = {f.name.lower() for f in spec.features}
    assert any("habit" in n or "streak" in n for n in names)
    assert any("dashboard" in n or "notification" in n or "streak" in n for n in names)
    assert any(f.priority in {"critical", "high"} for f in spec.features)
    assert "React" in spec.preferred_stack
    joined = " ".join(spec.search_queries).lower()
    assert "habit" in joined


def test_decompose_csv_parser_is_domain_specific():
    spec = decompose_idea("A Python package for parsing CSV files")
    assert spec.features
    blob = " ".join(f.name for f in spec.features).lower()
    assert "csv" in blob or "parsing" in blob or "python" in blob
    assert "language:Python" in " ".join(spec.search_queries)


def test_apply_requirements_overrides_heuristic_features():
    spec = apply_requirements(
        "build a notes app",
        title="Personal notes",
        features=[
            {"name": "Markdown editing", "priority": "critical"},
            {"name": "Full-text search", "priority": "high"},
            FeatureRequirement(name="Offline sync", priority="medium"),
        ],
        preferred_stack=["TypeScript"],
        constraints=["Local-first"],
    )
    assert spec.title == "Personal notes"
    assert [f.name for f in spec.features] == [
        "Markdown editing",
        "Full-text search",
        "Offline sync",
    ]
    assert spec.preferred_stack == ["TypeScript"]
    assert "Local-first" in spec.constraints
    assert spec.search_queries
    assert any("markdown" in q.lower() or "notes" in q.lower() for q in spec.search_queries)


def test_generate_queries_are_distinct_and_bounded():
    spec = decompose_idea(IDEA)
    queries = generate_queries(spec, count=4)
    assert 3 <= len(queries) <= 5
    assert len(set(queries)) == len(queries)
    assert any("language:Python" in q for q in queries)


def test_generate_queries_prefer_similar_project_phrasing():
    spec = decompose_idea("Help me build a simple portfolio website")
    queries = generate_queries(spec, count=5)
    joined = " ".join(queries).lower()
    assert "portfolio" in joined
    assert any(token in joined for token in ("alternative", "clone", "boilerplate", "starter", "template"))
