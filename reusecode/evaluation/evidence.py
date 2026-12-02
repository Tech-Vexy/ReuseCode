"""Evidence-backed feature classification.

The central rule from the plan: *a README mention alone must not establish that
a feature is implemented*. Evidence is therefore graded:

    README  <  SOURCE  <  TEST  <  EXECUTION

A requirement is only reported as ``Covered`` when implementation or test
evidence is found. Documentation-only mentions are reported as ``Partial`` with
an explicit limitation, and silence is reported as ``Missing``.
"""

from __future__ import annotations

import re

from ..discovery.inspection import _feature_keywords
from ..schemas import EvidenceType, FeatureFit, FeatureRequirement, InspectionResult

__all__ = ["classify_feature", "classify_features", "evidence_summary", "keyword_map"]

# Phrases that indicate a placeholder rather than a real implementation.
_STUB_MARKERS = (
    "not yet implemented",
    "not implemented",
    "todo",
    "coming soon",
    "planned:",
    "placeholder",
    "unimplemented",
)

# String literals and comments are data/documentation, not implementation.
_STRING_RE = re.compile(
    r'"""(?:.|\n)*?"""'
    r"|'''(?:.|\n)*?'''"
    r'|"(?:\\.|[^"\\\n])*"'
    r"|'(?:\\.|[^'\\\n])*'"
)
_LINE_COMMENT_RE = re.compile(r"#[^\n]*")


def keyword_map(spec) -> dict[str, list[str]]:
    return _feature_keywords(spec)


def _code_only(text: str) -> str:
    """Drop string literals and comments so documentation/data is not code.

    A permission key such as ``"view_reports"``, or a module docstring, is not
    an implementation. Only the remaining code structure (definitions, calls,
    identifiers) counts as SOURCE evidence.
    """
    without_strings = _STRING_RE.sub(" ", text)
    return _LINE_COMMENT_RE.sub(" ", without_strings)


def _matches(text: str, keywords: list[str]) -> list[str]:
    lowered = text.lower()
    return [kw for kw in keywords if kw in lowered]


# Windows around a keyword hit that reveal a statement of *absence* rather than
# a claim of implementation. A README saying "reporting is not yet implemented"
# must not be read as evidence that reporting exists.
_NEGATION_MARKERS = (
    "not yet implemented",
    "not implemented",
    "unimplemented",
    "planned",
    "roadmap",
    "coming soon",
    "future work",
    "no implementation",
    "to be implemented",
)
_NEGATION_WINDOW = 110


def _is_negated(text: str, index: int) -> bool:
    window = text[max(0, index - _NEGATION_WINDOW) : index + _NEGATION_WINDOW].lower()
    return any(marker in window for marker in _NEGATION_MARKERS)


def _positive_mentions(text: str, keywords: list[str]) -> list[str]:
    """Keywords that appear as a genuine claim (not inside a negation)."""
    lowered = text.lower()
    positives: list[str] = []
    for kw in keywords:
        start = 0
        while True:
            index = lowered.find(kw, start)
            if index < 0:
                break
            if not _is_negated(text, index):
                positives.append(kw)
                break
            start = index + len(kw)
    return positives


def _excerpt(text: str, keyword: str, width: int = 160) -> str:
    idx = text.lower().find(keyword)
    if idx < 0:
        return text[:width].replace("\n", " ").strip()
    start = max(0, idx - width // 2)
    end = min(len(text), idx + width // 2)
    return ("..." if start else "") + text[start:end].replace("\n", " ").strip() + ("..." if end < len(text) else "")


def _is_stub(text: str) -> bool:
    lowered = text.lower()
    if any(marker in lowered for marker in _STUB_MARKERS):
        return True
    # A body consisting only of ``...`` / ``pass`` is a placeholder.
    body = re.sub(r"\"\"\".*?\"\"\"", "", lowered, flags=re.DOTALL)
    body = re.sub(r"#.*", "", body)
    stripped = re.sub(r"[\s{}()\[\]:,]+", "", body)
    return stripped in {"...", "pass", ""}


def classify_feature(
    requirement: FeatureRequirement,
    keywords: list[str],
    inspection: InspectionResult,
) -> FeatureFit:
    """Classify a single requirement against an inspected repository."""
    test_files = set(inspection.test_files)

    source_files = {p: t for p, t in inspection.source_snippets.items() if p not in test_files}
    test_snippets = {p: t for p, t in inspection.source_snippets.items() if p in test_files}

    # A feature with a broad keyword set (e.g. the fallback requirement, whose
    # keywords are the idea's content words) must not be "Covered" by a single
    # incidental token - one generic hit is weak evidence, two is a signal.
    min_hits = 2 if len(keywords) >= 6 else 1

    def _strong(matches: list[str]) -> bool:
        return len(set(matches)) >= min_hits

    # --- SOURCE evidence -------------------------------------------------
    source_hits = [(p, _matches(_code_only(t), keywords), t) for p, t in source_files.items()]
    source_hits = [(p, m, t) for p, m, t in source_hits if m]
    source_hits.sort(key=lambda item: len(item[1]), reverse=True)
    strong_source = [h for h in source_hits if _strong(h[1])]

    test_hits = [(p, _matches(_code_only(t), keywords), t) for p, t in test_snippets.items()]
    test_hits = [(p, m, t) for p, m, t in test_hits if m]
    strong_tests = [h for h in test_hits if _strong(h[1])]

    readme_hits = _positive_mentions(inspection.readme_excerpt, keywords)

    if strong_source:
        path, matched, text = strong_source[0]
        if _is_stub(text):
            return FeatureFit(
                feature_name=requirement.name,
                status="Partial",
                evidence_type="SOURCE",
                evidence_location=path,
                evidence=_excerpt(text, matched[0]),
                limitations=["Implementation appears to be a placeholder/stub rather than a complete feature."],
            )
        # Tests referencing the same feature raise the evidence grade.
        if strong_tests:
            tpath, tmatched, ttext = strong_tests[0]
            return FeatureFit(
                feature_name=requirement.name,
                status="Covered",
                evidence_type="TEST",
                evidence_location=path,
                evidence=_excerpt(text, matched[0]),
                limitations=[f"Verified by tests in {tpath}: {_excerpt(ttext, tmatched[0], 100)}"],
            )
        return FeatureFit(
            feature_name=requirement.name,
            status="Covered",
            evidence_type="SOURCE",
            evidence_location=path,
            evidence=_excerpt(text, matched[0]),
            limitations=[],
        )

    # --- TEST-only evidence ---------------------------------------------
    if strong_tests:
        path, matched, text = strong_tests[0]
        return FeatureFit(
            feature_name=requirement.name,
            status="Partial",
            evidence_type="TEST",
            evidence_location=path,
            evidence=_excerpt(text, matched[0]),
            limitations=["Tests reference this feature but the implementation was not located in inspected files."],
        )

    # --- Weak keyword overlap -------------------------------------------
    if source_hits:
        path, matched, text = source_hits[0]
        if _is_stub(text):
            return FeatureFit(
                feature_name=requirement.name,
                status="Partial",
                evidence_type="SOURCE",
                evidence_location=path,
                evidence=_excerpt(text, matched[0]),
                limitations=["Implementation appears to be a placeholder/stub rather than a complete feature."],
            )
        return FeatureFit(
            feature_name=requirement.name,
            status="Partial",
            evidence_type="SOURCE",
            evidence_location=path,
            evidence=_excerpt(text, matched[0]),
            limitations=[
                f"Only weak keyword overlap ({', '.join(sorted(set(matched)))}) supports this "
                "requirement; a single incidental token is not enough to call it covered."
            ],
        )
    if test_hits:
        path, matched, text = test_hits[0]
        return FeatureFit(
            feature_name=requirement.name,
            status="Partial",
            evidence_type="TEST",
            evidence_location=path,
            evidence=_excerpt(text, matched[0]),
            limitations=["Tests weakly reference this feature but the implementation was not located in inspected files."],
        )

    # --- README-only evidence -------------------------------------------
    if readme_hits and _strong(readme_hits):
        return FeatureFit(
            feature_name=requirement.name,
            status="Partial",
            evidence_type="README",
            evidence_location="README",
            evidence=_excerpt(inspection.readme_excerpt, readme_hits[0]),
            limitations=[
                "Documentation claim only - no implementation or tests were located, "
                "so the claim is unverified."
            ],
        )

    return FeatureFit(
        feature_name=requirement.name,
        status="Missing",
        evidence_type="README",
        evidence_location="n/a",
        evidence="No implementation or documentation located for this requirement.",
        limitations=["Feature was not found in the inspected files."],
    )


def classify_features(spec, inspection: InspectionResult) -> list[FeatureFit]:
    keyword_map_ = keyword_map(spec)
    return [classify_feature(feature, keyword_map_.get(feature.name, [feature.name.lower()]), inspection) for feature in spec.features]


def evidence_summary(fits: list[FeatureFit]) -> dict[str, int]:
    counts = {"Covered": 0, "Partial": 0, "Missing": 0}
    for fit in fits:
        counts[fit.status] += 1
    return counts


def strongest_evidence(fits: list[FeatureFit]) -> EvidenceType | None:
    order: list[EvidenceType] = ["EXECUTION", "TEST", "SOURCE", "README"]
    found = {fit.evidence_type for fit in fits if fit.status != "Missing"}
    for level in order:
        if level in found:
            return level
    return None
