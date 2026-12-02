"""Stage 1 (idea understanding) and Stage 2 (software discovery).

``decompose_idea`` converts a natural-language idea into a structured
:class:`IdeaSpec`. The heuristic implementation here is deterministic and works
without an LLM, so the pipeline is fully testable and the agent can refine its
output afterwards.

``discover`` fans out several distinct GitHub queries, deduplicates the
results by repository identity, and produces a shortlist. Crucially it does not
clone anything - cloning is a separate, explicitly-gated stage.
"""

from __future__ import annotations

import asyncio
import math
import re
from datetime import UTC, datetime

from ..config import Settings
from ..connectors.github import ConnectorError, ConnectorStatus, GitHubConnector, parse_repo_metadata
from ..lexical import content_tokens, idea_vocab, word_similarity
from ..schemas import DiscoveryCandidate, DiscoveryResult, FeatureRequirement, IdeaSpec

__all__ = ["decompose_idea", "generate_queries", "discover", "shortlist"]

_STACK_KEYWORDS = (
    "python", "django", "flask", "fastapi", "sqlite", "postgres", "postgresql", "mysql",
    "javascript", "typescript", "react", "vue", "node", "go", "rust", "java", "kotlin",
    "swift", "ruby", "rails", "php", "laravel", "c#", ".net", "dart", "flutter",
)

# (regex trigger, canonical feature name, priority)
_FEATURE_PATTERNS: tuple[tuple[str, str, str], ...] = (
    (r"\bregistration\b|\benrol(?:l)?ment\b|\bsign[- ]?up\b", "Student registration", "critical"),
    (r"\brbac\b|role[- ]based access|\bpermissions?\b|\bauthoriz", "Role-based access control", "critical"),
    (r"\bauthentication\b|\blogin\b|\bsso\b", "Authentication", "high"),
    (r"\breport(?:ing|s)?\b|\breport card\b|\btranscript", "Academic reporting", "high"),
    (r"\battendance\b", "Attendance tracking", "medium"),
    (r"\bgrad(?:e|ing|es)\b|\bmarks?\b", "Grading", "medium"),
    (r"\btimetabl|\bschedul", "Timetabling", "medium"),
    (r"\bpayment|\bbilling|\bfees?\b|\binvoic", "Fee management", "medium"),
    (r"\bnotification|\balerts?\b|\bemail\b|\bsms\b", "Notifications", "low"),
    (r"\bdashboard\b|\banalytics\b|\bstatistics\b", "Dashboard", "low"),
    (r"\boffline\b|\bself[- ]host", "Offline operation", "high"),
    (r"\bsync\b|\breplication\b", "Data synchronisation", "medium"),
    (r"\bmulti[- ]tenant\b|\bmulti[- ]school\b", "Multi-tenancy", "low"),
    (r"\bapi\b|\brest\b|\bgraphql\b", "API surface", "medium"),
)

_CONSTRAINT_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\boffline[- ]first\b|\bworks offline\b", "Offline support"),
    (r"\bsingle (?:school|tenant)\b", "Single school deployment"),
    (r"\bself[- ]hosted\b|\bon[- ]prem", "Self-hosted"),
    (r"\blow[- ]bandwidth\b", "Low-bandwidth friendly"),
    (r"\bno cloud\b|\bwithout cloud\b", "No cloud dependency"),
    (r"\bmobile\b", "Mobile friendly"),
    (r"\bgdpr\b|\bprivacy\b", "Privacy sensitive"),
)


def _tokens(text: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9+#.]+", text.lower()) if t]


def _derive_title(raw_idea: str) -> str:
    cleaned = re.sub(r"\s+", " ", raw_idea.strip())
    if not cleaned:
        return "Untitled idea"
    words = cleaned.split(" ")
    title = " ".join(words[:10])
    return title[:1].upper() + title[1:]


def decompose_idea(raw_idea: str) -> IdeaSpec:
    """Deterministically convert a raw idea into structured requirements."""
    lowered = raw_idea.lower()

    preferred_stack: list[str] = []
    for kw in _STACK_KEYWORDS:
        if re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", lowered):
            preferred_stack.append(kw.capitalize() if kw.isalpha() else kw)

    features: list[FeatureRequirement] = []
    seen: set[str] = set()
    for pattern, name, priority in _FEATURE_PATTERNS:
        if re.search(pattern, lowered) and name not in seen:
            seen.add(name)
            features.append(FeatureRequirement(name=name, description=f"Derived from idea text: {name}", priority=priority))  # type: ignore[arg-type]

    if not features:  # always leave the evaluator with something to match on
        features.append(
            FeatureRequirement(name="Core domain functionality", description=raw_idea, priority="critical")
        )

    constraints: list[str] = []
    for pattern, label in _CONSTRAINT_PATTERNS:
        if re.search(pattern, lowered) and label not in constraints:
            constraints.append(label)

    spec = IdeaSpec(
        raw_idea=raw_idea,
        title=_derive_title(raw_idea),
        preferred_stack=preferred_stack,
        constraints=constraints,
        features=features,
    )
    spec.search_queries = generate_queries(spec, count=4)
    return spec


def _language_qualifier(spec: IdeaSpec) -> str:
    for stack in spec.preferred_stack:
        if stack.lower() in {"python", "javascript", "typescript", "go", "rust", "java", "ruby", "php"}:
            return f"language:{stack}"
    return ""


def generate_queries(spec: IdeaSpec, count: int = 4) -> list[str]:
    """Generate 3-5 *distinct* GitHub search queries from an idea spec."""
    vocab = idea_vocab(spec.raw_idea, spec.title)
    title_terms = (
        " ".join(content_tokens(spec.title, limit=6))
        or " ".join(_tokens(spec.title)[:5])
        or "software"
    )
    lang = _language_qualifier(spec)
    feature_terms = " ".join(
        dict.fromkeys(t for f in spec.features[:3] for t in content_tokens(f.name, limit=4))
    )[:120]
    critical = (
        " ".join(
            dict.fromkeys(t for f in spec.critical_features()[:2] for t in content_tokens(f.name, limit=4))
        )[:120]
        or feature_terms
    )

    templates = [
        f"{title_terms} {lang}".strip(),
        f"{critical} {lang}".strip(),
        f"{title_terms} template starter {lang}".strip(),
        f"{feature_terms} library {lang}".strip(),
        f"awesome {title_terms}",
    ]

    queries: list[str] = []
    for query in templates:
        normalized = " ".join(query.split())
        if not normalized or normalized in queries:
            continue
        # Drop queries that share no content word with the idea - they can
        # only return unrelated repositories (e.g. a bare "library" query).
        if vocab and not (set(_tokens(normalized)) & vocab):
            continue
        queries.append(normalized)
    return queries[: max(3, min(5, count))]


def _recency_score(pushed_at: datetime | None) -> float:
    if pushed_at is None:
        return 0.0
    if pushed_at.tzinfo is None:
        pushed_at = pushed_at.replace(tzinfo=UTC)
    age_days = max(0, (datetime.now(UTC) - pushed_at).days)
    return max(0.0, 1.0 - age_days / 1095.0)  # fades to 0 over ~3 years


def _stars_score(stars: int) -> float:
    return min(1.0, math.log10(stars + 1) / 4.0)  # saturates around 10k stars


def _score_candidate(candidate: DiscoveryCandidate, idea_terms: set[str]) -> float:
    """Rank a candidate: popularity signals plus lexical relevance to the idea.

    Without the relevance term, a popular but unrelated repository can outrank
    a mediocre but on-topic one purely on stars and recency.
    """
    repo_text = f"{candidate.full_name} {candidate.description or ''}"
    relevance = word_similarity(idea_terms, repo_text) if idea_terms else 0.0
    return round(
        0.30 * relevance
        + 0.25 * _recency_score(candidate.pushed_at)
        + 0.20 * _stars_score(candidate.stars)
        + 0.15 * min(1.0, len(candidate.matched_queries) / 3.0)
        + 0.10 * (1.0 if candidate.license_spdx else 0.0),
        4,
    )


def shortlist(
    candidates: list[DiscoveryCandidate], size: int, deep_size: int
) -> tuple[list[str], list[str]]:
    """Return ``(shortlist, deep_inspection)`` repository names by score."""
    ranked = sorted(candidates, key=lambda c: c.score_hint, reverse=True)
    shortlist_names = [c.full_name for c in ranked[:size]]
    deep_names = [c.full_name for c in ranked[:deep_size]]
    return shortlist_names, deep_names


async def discover(
    connector: GitHubConnector,
    spec: IdeaSpec,
    settings: Settings,
    *,
    queries: list[str] | None = None,
    status: ConnectorStatus | None = None,
) -> DiscoveryResult:
    """Run the discovery fan-out and return a de-duplicated candidate set.

    ``status`` lets a caller that already probed the connector (e.g. the agent's
    ``verify_connector`` step) skip a second round of route checks.
    """
    queries = queries or spec.search_queries or generate_queries(spec, count=settings.search_queries)
    queries = queries[: settings.search_queries]

    status = status or await connector.verify()
    result = DiscoveryResult(
        idea_title=spec.title,
        queries=queries,
        connector_verified=status.reachable,
    )
    if not status.reachable:
        result.search_errors.append(status.detail or "connector unreachable")
        return result

    async def run_query(query: str) -> tuple[str, list[dict]]:
        try:
            return query, await connector.search_repositories(query, per_page=settings.search_results_per_query)
        except ConnectorError as exc:
            return query, [{"__error__": str(exc)}]

    batches = await asyncio.gather(*(run_query(q) for q in queries))

    by_name: dict[str, DiscoveryCandidate] = {}
    raw_count = 0
    for query, items in batches:
        for item in items:
            if "__error__" in item:
                result.search_errors.append(f"{query}: {item['__error__']}")
                continue
            raw_count += 1
            meta = parse_repo_metadata(item)
            existing = by_name.get(meta.full_name)
            if existing is None:
                by_name[meta.full_name] = DiscoveryCandidate(
                    full_name=meta.full_name,
                    url=meta.url,
                    description=meta.description,
                    stars=meta.stars,
                    primary_language=meta.primary_language,
                    pushed_at=meta.pushed_at,
                    license_spdx=meta.license_spdx,
                    matched_queries=[query],
                )
            else:
                existing.matched_queries.append(query)

    idea_terms = idea_vocab(spec.raw_idea, spec.title)
    for candidate in by_name.values():
        candidate.score_hint = _score_candidate(candidate, idea_terms)

    candidates = sorted(by_name.values(), key=lambda c: c.score_hint, reverse=True)
    shortlist_names, deep_names = shortlist(candidates, settings.shortlist_size, settings.deep_inspection_size)

    result.raw_candidates = raw_count
    result.deduplicated = len(candidates)
    result.candidates = candidates
    result.shortlist = shortlist_names
    result.deep_inspection = deep_names
    return result
