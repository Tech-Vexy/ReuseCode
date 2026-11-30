"""Stage 5 - evidence grading.

The plan's hard rule: a README mention alone must not establish that a feature
is implemented. These tests exercise that rule directly.
"""

from __future__ import annotations

from reusecode.discovery.inspection import shallow_inspect, targeted_inspect
from reusecode.discovery.metadata import fetch_metadata
from reusecode.discovery.search import decompose_idea
from reusecode.evaluation.evidence import _code_only, classify_features
from reusecode.schemas import FeatureRequirement, IdeaSpec, InspectionResult, Priority

from .conftest import IDEA


def _spec(*names_and_priorities: tuple[str, Priority]) -> IdeaSpec:
    return IdeaSpec(
        raw_idea="test",
        features=[FeatureRequirement(name=n, priority=p) for n, p in names_and_priorities],
    )


def test_code_only_strips_string_literals_and_comments():
    source = 'PERMISSIONS = {"view_reports": True}  # grants reporting access\n' \
             "def register_student(role):\n    return role\n"
    cleaned = _code_only(source)
    assert "view_reports" not in cleaned
    assert "grants reporting access" not in cleaned
    assert "register_student" in cleaned


def test_readme_claim_is_only_partial_not_covered():
    spec = _spec(("Authentication", "high"))
    inspection = InspectionResult(full_name="x/y", readme_excerpt="We support authentication with login.")
    fit = classify_features(spec, inspection)[0]
    assert fit.status == "Partial"
    assert fit.evidence_type == "README"


def test_negated_readme_claim_is_missing():
    spec = _spec(("Authentication", "high"))
    inspection = InspectionResult(
        full_name="x/y", readme_excerpt="Authentication is not yet implemented."
    )
    fit = classify_features(spec, inspection)[0]
    assert fit.status == "Missing"


def test_permission_string_is_not_reporting_evidence():
    """`"view_reports"` inside an RBAC table must not count as reporting code."""
    spec = _spec(("Academic reporting", "high"))
    inspection = InspectionResult(
        full_name="x/y",
        source_snippets={
            "app/auth.py": 'PERMISSIONS = {"admin": {"view_reports"}}\n'
            "def has_permission(role, perm):\n    return perm in PERMISSIONS\n"
        },
    )
    fit = classify_features(spec, inspection)[0]
    assert fit.status == "Missing"


async def test_awesome_list_is_never_covered(connector, offline_settings):
    spec = decompose_idea(IDEA)
    metadata = await fetch_metadata(connector, "awesome/awesome-school-management")
    inspection = await shallow_inspect(connector, metadata.full_name, metadata, offline_settings)
    inspection = await targeted_inspect(connector, inspection, spec, offline_settings)

    fits = classify_features(spec, inspection)
    assert fits, "expected the spec features to be evaluated"
    assert all(f.status == "Missing" for f in fits)


async def test_schoolflow_reports_are_missing_but_rbac_is_covered(connector, offline_settings):
    spec = decompose_idea(IDEA)
    metadata = await fetch_metadata(connector, "schoolflow/schoolflow")
    inspection = await shallow_inspect(connector, metadata.full_name, metadata, offline_settings)
    inspection = await targeted_inspect(connector, inspection, spec, offline_settings)

    by_name = {f.feature_name: f for f in classify_features(spec, inspection)}
    assert by_name["Role-based access control"].status == "Covered"
    assert by_name["Academic reporting"].status == "Missing"
