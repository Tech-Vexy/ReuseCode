"""Stage 5/6 - scoring and verdict generation.

Scores are computed from *measured* signals only (coverage, licence, activity,
manifests, tests). No compatibility percentages are invented: every number here
is derived from a stated input, and the rationale lists what was found.
"""

from __future__ import annotations

from datetime import UTC, datetime

from ..discovery.inspection import COPYLEFT
from ..lexical import idea_vocab, word_similarity
from ..schemas import (
    IdeaSpec,
    InspectionResult,
    RepoEvaluation,
    RepoMetadata,
    VerdictType,
)
from .evidence import classify_features, evidence_summary, strongest_evidence

__all__ = [
    "PRIORITY_WEIGHTS",
    "weighted_coverage",
    "evaluate_repository",
    "decide_verdict",
    "choose_recommendation",
    "score_breakdown_weights",
]

PRIORITY_WEIGHTS = {"critical": 3.0, "high": 2.0, "medium": 1.0, "low": 0.5}
_STATUS_VALUE = {"Covered": 1.0, "Partial": 0.5, "Missing": 0.0}

# Component weights for the overall 0-100 score.
score_breakdown_weights = {
    "functional_fit": 0.40,
    "license": 0.10,
    "activity": 0.10,
    "stack_match": 0.10,
    "documentation": 0.05,
    "runnability": 0.10,
    "dependencies": 0.05,
    "extensibility": 0.10,
}

PERMISSIVE = {"MIT", "APACHE-2.0", "BSD-2-CLAUSE", "BSD-3-CLAUSE", "ISC", "0BSD", "UNLICENSE", "CC0-1.0"}


def weighted_coverage(evaluation: RepoEvaluation, spec: IdeaSpec) -> float:
    """Priority-weighted feature coverage in [0, 1]."""
    priority_by_name = {f.name: f.priority for f in spec.features}
    total_weight = 0.0
    earned = 0.0
    for fit in evaluation.feature_breakdown:
        weight = PRIORITY_WEIGHTS[priority_by_name.get(fit.feature_name, "medium")]
        total_weight += weight
        earned += weight * _STATUS_VALUE[fit.status]
    return round(earned / total_weight, 4) if total_weight else 0.0


def _license_score(spdx: str | None) -> tuple[float, str | None]:
    if not spdx:
        return 0.0, "No license detected: reuse rights unclear."
    upper = spdx.upper()
    if upper in PERMISSIVE:
        return 1.0, None
    if upper in COPYLEFT:
        return 0.5, f"Copyleft ({spdx}): derivative work must preserve licence obligations."
    return 0.6, f"Unclassified licence ({spdx}); review manually."


def _activity_score(metadata: RepoMetadata) -> float:
    if metadata.pushed_at is None:
        return 0.0
    pushed = metadata.pushed_at
    if pushed.tzinfo is None:
        pushed = pushed.replace(tzinfo=UTC)
    age_days = max(0, (datetime.now(UTC) - pushed).days)
    base = max(0.0, 1.0 - age_days / 1095.0)
    if metadata.latest_release:
        base = min(1.0, base + 0.1)
    if metadata.archived:
        base *= 0.3
    return round(base, 4)


def _stack_score(metadata: RepoMetadata, spec: IdeaSpec) -> tuple[float, str]:
    if not metadata.primary_language:
        return 0.2, "Primary language unknown; stack match could not be established."
    lang = metadata.primary_language.lower()
    preferred = [s.lower() for s in spec.preferred_stack]
    if preferred and lang in preferred:
        return 1.0, f"Primary language {metadata.primary_language} matches the preferred stack."
    if not preferred:
        return 0.7, f"Primary language {metadata.primary_language}; idea did not specify a stack."
    return 0.3, f"Primary language {metadata.primary_language} differs from preferred stack {spec.preferred_stack}."


def _documentation_score(inspection: InspectionResult) -> float:
    if not inspection.readme_excerpt:
        return 0.1
    base = 0.6 if len(inspection.readme_excerpt) < 500 else 0.8
    if inspection.docs_files:
        base = min(1.0, base + 0.2)
    return base


def _runnability_score(inspection: InspectionResult, executed: bool) -> tuple[float, str]:
    if executed:
        return 1.0, "Build/tests were executed inside the Sprite."
    if inspection.manifests and inspection.entrypoints:
        return 0.75, "Dependency manifest and an entrypoint were found (not yet executed)."
    if inspection.manifests:
        return 0.5, "Dependency manifest found, but no obvious entrypoint."
    return 0.2, "No dependency manifest or entrypoint found."


def _dependency_score(inspection: InspectionResult) -> float:
    dep_count = sum(len(m.dependencies) for m in inspection.manifests)
    if dep_count == 0:
        return 0.4
    if dep_count <= 15:
        return 1.0
    if dep_count <= 40:
        return 0.7
    return 0.4


def _extensibility_score(inspection: InspectionResult, metadata: RepoMetadata) -> float:
    score = 0.3
    has_source = any(f.path.lower().endswith((".py", ".js", ".ts", ".go", ".rs", ".rb", ".php", ".java")) for f in inspection.tree)
    if has_source:
        score += 0.3
    if inspection.test_files:
        score += 0.2
    if metadata.license_spdx:
        score += 0.1
    if metadata.archived:
        score -= 0.3
    return round(max(0.0, min(1.0, score)), 4)


def evaluate_repository(
    metadata: RepoMetadata,
    inspection: InspectionResult,
    spec: IdeaSpec,
    *,
    executed: bool = False,
) -> RepoEvaluation:
    """Produce a scored, evidence-backed evaluation for one repository."""
    fits = classify_features(spec, inspection)
    evaluation = RepoEvaluation(
        full_name=metadata.full_name,
        url=metadata.url,
        commit_sha=metadata.commit_sha or inspection.commit_sha,
        license_spdx=metadata.license_spdx,
        license_warning=inspection.license_warning,
        activity_summary=metadata.activity_summary(),
        feature_breakdown=fits,
    )

    lic_score, lic_note = _license_score(metadata.license_spdx)
    stack_score, stack_note = _stack_score(metadata, spec)
    run_score, run_note = _runnability_score(inspection, executed)

    components = {
        "functional_fit": weighted_coverage(evaluation, spec),
        "license": lic_score,
        "activity": _activity_score(metadata),
        "stack_match": stack_score,
        "documentation": _documentation_score(inspection),
        "runnability": run_score,
        "dependencies": _dependency_score(inspection),
        "extensibility": _extensibility_score(inspection, metadata),
    }
    evaluation.score_breakdown = {k: round(v, 4) for k, v in components.items()}
    evaluation.score = round(100 * sum(components[k] * w for k, w in score_breakdown_weights.items()), 2)

    evaluation.stack_match = stack_note
    evaluation.runnability_notes = run_note
    evaluation.extensibility_notes = (
        f"{len(inspection.test_files)} test file(s), "
        f"{sum(1 for f in inspection.tree if f.kind == 'file')} file(s) in tree, "
        f"archived={metadata.archived}."
    )

    verdict, rationale, risks, next_steps = decide_verdict(evaluation, spec, inspection, metadata)
    evaluation.verdict = verdict
    evaluation.verdict_rationale = rationale
    evaluation.risks = risks
    evaluation.next_steps = next_steps
    if lic_note:
        evaluation.risks.insert(0, lic_note)

    # Lexical relevance: how much of the idea's content vocabulary shows up in
    # the repository's own description and README. Recorded like the vector
    # stage's semantic_fit bonus - a small score nudge, not a verdict input.
    idea_terms = idea_vocab(spec.raw_idea, spec.title)
    repo_text = " ".join(
        part
        for part in (metadata.full_name, metadata.description or "", inspection.readme_excerpt[:2000])
        if part
    )
    lexical = word_similarity(idea_terms, repo_text)
    if lexical > 0:
        bonus = round(10.0 * lexical, 2)
        evaluation.score = round(min(100.0, evaluation.score + bonus), 2)
        evaluation.score_breakdown["lexical_fit"] = bonus
        evaluation.verdict_rationale += (
            f" Lexical overlap between the idea and repository text: {lexical:.2f} (+{bonus} score)."
        )

    evaluation.index_status = "deeply_inspected"
    return evaluation


def decide_verdict(
    evaluation: RepoEvaluation,
    spec: IdeaSpec,
    inspection: InspectionResult,
    metadata: RepoMetadata,
) -> tuple[VerdictType, str, list[str], list[str]]:
    """Turn evidence into a USE / FORK / COMBINE / BUILD / INSUFFICIENT decision."""
    fits = evaluation.feature_breakdown
    counts = evidence_summary(fits)
    coverage = weighted_coverage(evaluation, spec)
    strongest = strongest_evidence(fits)

    critical = [f for f in fits if _priority(spec, f.feature_name) == "critical"]
    critical_covered = sum(1 for f in critical if f.status == "Covered")
    critical_missing = sum(1 for f in critical if f.status == "Missing")

    has_implementation = strongest in {"SOURCE", "TEST", "EXECUTION"}
    risks: list[str] = []

    if not inspection.tree and not inspection.readme_excerpt:
        return (
            "InsufficientEvidence",
            "Repositories could not be inspected (no tree and no README retrieved); no reliable recommendation is possible.",
            ["Repository inspection failed or the connector returned no content."],
            ["Re-run inspection once connector access is verified."],
        )

    if not has_implementation:
        # No SOURCE/TEST/EXECUTION evidence anywhere. By the plan's central rule,
        # a README claim alone must not establish that a feature is implemented,
        # so nothing here is safely reusable - that is a BUILD, not an evidence
        # gap (discovery already ran; there is simply nothing to reuse).
        if counts["Partial"] > 0:
            return (
                "Build",
                "Only documentation-level claims were found; no implementation or tests evidence any requirement, so nothing here is safely reusable.",
                ["Documentation claims were not corroborated by code or tests."],
                ["Confirm with a targeted manual review before discarding these candidates."],
            )
        return (
            "Build",
            "No implementation of the required features was located in this repository.",
            [],
            ["Prefer the highest-scoring candidate that does carry implementation evidence."],
        )

    if coverage >= 0.85 and critical_missing == 0 and critical_covered == len(critical):
        return (
            "Use",
            f"All critical requirements are covered with {strongest or 'README'}-level evidence "
            f"(weighted coverage {coverage:.0%}); the existing implementation satisfies the idea with minimal change.",
            risks,
            ["Pin the dependency/commit and adopt the project as-is; monitor upstream changes."],
        )

    if coverage >= 0.45 and critical_covered >= 1 and inspection.entrypoints:
        missing = [f.feature_name for f in fits if f.status == "Missing"]
        return (
            "Fork",
            f"A usable foundation exists: weighted coverage {coverage:.0%} with {critical_covered} critical "
            f"feature(s) backed by {strongest} evidence. The project must be forked and extended.",
            risks + [f"Missing functionality: {', '.join(missing) or 'none'}."],
            ["Fork the repository, implement the missing features, and keep upstream attribution."],
        )

    if coverage >= 0.30 and inspection.entrypoints and critical_missing == 0:
        return (
            "Fork",
            f"A thin but real foundation exists (weighted coverage {coverage:.0%}, entrypoint present). "
            "Significant extension work is required.",
            risks,
            ["Fork the repository and treat it as a skeleton; budget time for the missing features."],
        )

    return (
        "Build",
        f"Only isolated pieces are reusable (weighted coverage {coverage:.0%}); no single repository forms a "
        "suitable foundation for the whole idea.",
        [f"Coverage is too low to fork safely ({coverage:.0%})."],
        ["Build the application, optionally reusing the specific modules identified as covered."],
    )


def _priority(spec: IdeaSpec, feature_name: str) -> str:
    for feature in spec.features:
        if feature.name == feature_name:
            return feature.priority
    return "medium"


def choose_recommendation(
    evaluations: list[RepoEvaluation],
    spec: IdeaSpec,
    *,
    discovery_adequate: bool,
) -> tuple[RepoEvaluation | None, VerdictType, str]:
    """Choose an overall verdict across all evaluated repositories."""
    if not evaluations:
        return None, "InsufficientEvidence", "No repositories were inspected; no recommendation can be made."

    ranked = sorted(evaluations, key=lambda e: e.score, reverse=True)
    best = ranked[0]

    if not discovery_adequate:
        return (
            best,
            "InsufficientEvidence",
            "Search coverage or inspection depth was insufficient to make a reliable recommendation. "
            f"Best available candidate is {best.full_name} (score {best.score}).",
        )

    if best.verdict in {"Use", "Fork"}:
        return best, best.verdict, best.verdict_rationale

    # COMBINE recognition: no single repository covers the critical set, but the
    # union of critical features covered across candidates does.
    critical_features = spec.critical_features()
    if critical_features:
        union_covered = {
            fit.feature_name
            for evaluation in evaluations
            for fit in evaluation.feature_breakdown
            if fit.status in {"Covered", "Partial"} and _priority(spec, fit.feature_name) == "critical"
        }
        if len(union_covered) == len(critical_features) and best.verdict == "Build":
            return (
                best,
                "Combine",
                "No single repository satisfies the critical requirements, but multiple candidates "
                "cover them collectively. Multi-repository composition is recognised here but is out of "
                "scope for the MVP - the plan records this as a COMBINE opportunity.",
            )

    return best, best.verdict, best.verdict_rationale
