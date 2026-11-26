"""Stage 1 - idea understanding (requirement decomposition)."""

from __future__ import annotations

from reusecode.discovery.search import decompose_idea, generate_queries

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


def test_generate_queries_are_distinct_and_bounded():
    spec = decompose_idea(IDEA)
    queries = generate_queries(spec, count=4)
    assert 3 <= len(queries) <= 5
    assert len(set(queries)) == len(queries)
    assert any("language:Python" in q for q in queries)
