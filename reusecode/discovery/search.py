"""Stage 1 (idea understanding) and Stage 2 (software discovery).

``decompose_idea`` converts a natural-language idea into a structured
:class:`IdeaSpec`. The heuristic implementation here is deterministic and works
without an LLM, so the pipeline is fully testable and the agent can refine its
output afterwards via ``apply_requirements``.

``discover`` fans out several distinct GitHub queries, deduplicates the
results by repository identity, and produces a shortlist. Crucially it does not
clone anything - cloning is a separate, explicitly-gated stage.
"""

from __future__ import annotations

import asyncio
import math
import re
from collections.abc import Iterable
from datetime import UTC, datetime

from ..config import Settings
from ..connectors.github import ConnectorError, ConnectorStatus, GitHubConnector, parse_repo_metadata
from ..lexical import GENERIC_TERMS, STOPWORDS, content_tokens, idea_vocab, word_similarity
from ..schemas import DiscoveryCandidate, DiscoveryResult, FeatureRequirement, IdeaSpec, Priority

__all__ = [
    "decompose_idea",
    "apply_requirements",
    "generate_queries",
    "discover",
    "shortlist",
]

_STACK_KEYWORDS = (
    "python", "django", "flask", "fastapi", "sqlite", "postgres", "postgresql", "mysql",
    "javascript", "typescript", "react", "vue", "node", "go", "rust", "java", "kotlin",
    "swift", "ruby", "rails", "php", "laravel", "c#", ".net", "dart", "flutter",
)

# Cross-domain capability lexicon. Domain-specific names still come from the
# idea text when the user lists them explicitly ("needs student registration").
# (regex trigger, canonical feature name, priority)
_CAPABILITY_LEXICON: tuple[tuple[str, str, Priority], ...] = (
    (r"\brbac\b|role[- ]based access|\bpermissions?\b|\bauthoriz", "Role-based access control", "critical"),
    (r"\bauthentication\b|\blogin\b|\bsso\b|\boauth\b", "Authentication", "high"),
    (r"\bregistration\b|\benrol(?:l)?ment\b|\bsign[- ]?up\b|\buser accounts?\b", "User registration", "critical"),
    (r"\breport(?:ing|s)?\b|\breport card\b|\btranscript", "Reporting", "high"),
    (r"\battendance\b", "Attendance tracking", "medium"),
    (r"\bgrad(?:e|ing|es)\b|\bmarks?\b", "Grading", "medium"),
    (r"\btimetabl|\bschedul", "Scheduling", "medium"),
    (r"\bpayment|\bbilling|\bfees?\b|\binvoic", "Payments and billing", "medium"),
    (r"\bnotification|\balerts?\b|\breminders?\b|\bemail\b|\bsms\b", "Notifications", "low"),
    (r"\bstreaks?\b", "Streak tracking", "high"),
    (r"\bdashboard\b|\banalytics\b|\bstatistics\b", "Dashboard", "low"),
    (r"\boffline\b|\bself[- ]host", "Offline operation", "high"),
    (r"\bsync\b|\breplication\b", "Data synchronisation", "medium"),
    (r"\bmulti[- ]tenant\b|\bmulti[- ]school\b", "Multi-tenancy", "low"),
    (r"\bapi\b|\brest\b|\bgraphql\b", "API surface", "medium"),
    (r"\bcraigslist\b|\bmarketplace\b|\bclassified", "Marketplace listings", "high"),
    (r"\bchat\b|\bmessag(?:e|ing)\b|\brealtime\b|\breal[- ]time\b", "Messaging", "medium"),
    (r"\bsearch\b|\bfull[- ]?text\b|\belastic", "Search", "medium"),
    (r"\bcache\b|\bcaching\b|\bredis\b", "Caching", "low"),
    (r"\bci\b|\bcd\b|\bpipeline\b|\bdeploy", "CI/CD", "low"),
    (r"\bportfolio\b", "Portfolio site", "critical"),
)

_CONSTRAINT_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\boffline[- ]first\b|\bworks offline\b", "Offline support"),
    (r"\bsingle (?:school|tenant|org(?:anization)?|user)\b", "Single-tenant deployment"),
    (r"\bself[- ]hosted\b|\bon[- ]prem", "Self-hosted"),
    (r"\blow[- ]bandwidth\b", "Low-bandwidth friendly"),
    (r"\bno cloud\b|\bwithout cloud\b", "No cloud dependency"),
    (r"\bmobile\b", "Mobile friendly"),
    (r"\bgdpr\b|\bprivacy\b", "Privacy sensitive"),
    (r"\bopen[- ]source\b|\bmit license\b|\bapache license\b", "Open-source friendly"),
    (r"\blocal[- ]first\b", "Local-first"),
)

# Pulls explicit capability lists out of free text ("Needs X, Y and Z").
_NEED_LIST_RE = re.compile(
    r"(?:needs?|requires?|must have|should have|including)\s+([^.;]+)",
    re.IGNORECASE,
)

_PRIORITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def _tokens(text: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9+#.]+", text.lower()) if t]


def _title_case_phrase(phrase: str) -> str:
    cleaned = re.sub(r"\s+", " ", phrase.strip(" .,;:"))
    if not cleaned:
        return ""
    return cleaned[:1].upper() + cleaned[1:]


def _derive_title(raw_idea: str) -> str:
    cleaned = re.sub(r"\s+", " ", raw_idea.strip())
    if not cleaned:
        return "Untitled idea"
    # Prefer the product-shaped clause after "build/create a ..." when present.
    match = re.search(
        r"(?:build|create|make|implement|write)\s+(?:an?\s+|the\s+)?(.+?)(?:\s+for\b|\s+with\b|\s+using\b|$)",
        cleaned,
        re.IGNORECASE,
    )
    if match:
        candidate = _title_case_phrase(match.group(1))
        if len(content_tokens(candidate)) >= 1:
            words = candidate.split(" ")
            return " ".join(words[:10])
    words = cleaned.split(" ")
    title = " ".join(words[:10])
    return title[:1].upper() + title[1:]


def _feature_token_set(name: str) -> set[str]:
    return set(content_tokens(name))


def _features_overlap(left: str, right: str) -> bool:
    """True when two feature names likely describe the same capability."""
    if left.lower() == right.lower():
        return True
    a, b = _feature_token_set(left), _feature_token_set(right)
    if not a or not b:
        return False
    shared = a & b
    return bool(shared) and len(shared) / min(len(a), len(b)) >= 0.5


def _priority_for_phrase(phrase: str) -> Priority:
    lowered = phrase.lower()
    for pattern, _name, priority in _CAPABILITY_LEXICON:
        if re.search(pattern, lowered):
            return priority
    return "critical"


def _extract_listed_features(raw_idea: str) -> list[FeatureRequirement]:
    """Extract capabilities from explicit need/require lists in the idea text."""
    features: list[FeatureRequirement] = []
    seen: set[str] = set()
    for match in _NEED_LIST_RE.finditer(raw_idea):
        chunk = match.group(1)
        # Drop trailing stack clauses ("..., built with Python").
        chunk = re.split(r"\b(?:built|written|implemented)\s+with\b", chunk, maxsplit=1)[0]
        parts = re.split(r",|\band\b", chunk)
        for part in parts:
            name = _title_case_phrase(part)
            if not name:
                continue
            tokens = content_tokens(name)
            if not tokens:
                continue
            # Skip pure stack fragments accidentally captured.
            if all(t in {*_STACK_KEYWORDS, "sqlite", "postgres"} for t in _tokens(name)):
                continue
            key = name.lower()
            if key in seen or any(_features_overlap(name, existing) for existing in seen):
                continue
            seen.add(key)
            features.append(
                FeatureRequirement(
                    name=name,
                    description=f"Stated requirement from idea: {name}",
                    priority=_priority_for_phrase(name),
                )
            )
    return features


def _lexicon_features(raw_idea: str, existing: list[FeatureRequirement]) -> list[FeatureRequirement]:
    lowered = raw_idea.lower()
    added: list[FeatureRequirement] = []
    for pattern, name, priority in _CAPABILITY_LEXICON:
        if not re.search(pattern, lowered):
            continue
        if any(_features_overlap(name, f.name) for f in existing + added):
            continue
        added.append(
            FeatureRequirement(
                name=name,
                description=f"Derived from idea text: {name}",
                priority=priority,
            )
        )
    return added


def _domain_feature_from_idea(raw_idea: str) -> FeatureRequirement:
    """Synthesize one critical feature from idea content words when nothing else matched."""
    title = _derive_title(raw_idea)
    words = [
        w
        for w in title.split()
        if w.lower() not in STOPWORDS and w.lower() not in GENERIC_TERMS and len(w) > 1
    ]
    if words:
        name = _title_case_phrase(" ".join(words[:6]))
        return FeatureRequirement(name=name, description=raw_idea, priority="critical")
    tokens = content_tokens(raw_idea, limit=4)
    if tokens:
        name = " ".join(t.capitalize() for t in tokens[:3])
        return FeatureRequirement(name=name, description=raw_idea, priority="critical")
    return FeatureRequirement(
        name="Core domain functionality",
        description=raw_idea,
        priority="critical",
    )


def _has_strong_feature(features: list[FeatureRequirement]) -> bool:
    return any(f.priority in {"critical", "high"} for f in features)


def _extract_stack(lowered: str) -> list[str]:
    preferred_stack: list[str] = []
    for kw in _STACK_KEYWORDS:
        if re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", lowered):
            preferred_stack.append(kw.capitalize() if kw.isalpha() else kw)
    return preferred_stack


def _extract_constraints(lowered: str) -> list[str]:
    constraints: list[str] = []
    for pattern, label in _CONSTRAINT_PATTERNS:
        if re.search(pattern, lowered) and label not in constraints:
            constraints.append(label)
    return constraints


def decompose_idea(raw_idea: str) -> IdeaSpec:
    """Deterministically convert a raw idea into structured requirements.

    Domain-agnostic: explicit need-lists become features with the user's own
    phrasing; a cross-domain capability lexicon fills cross-cutting concerns;
    unknown ideas still get a content-derived critical feature instead of a
    useless generic placeholder.
    """
    lowered = raw_idea.lower()
    preferred_stack = _extract_stack(lowered)
    features = _extract_listed_features(raw_idea)
    features.extend(_lexicon_features(raw_idea, features))
    # Cross-cutting lexicon hits alone (e.g. only "Dashboard") are not enough
    # to search for similar projects - anchor on the idea's domain language.
    if not features or not _has_strong_feature(features):
        anchor = _domain_feature_from_idea(raw_idea)
        if not any(_features_overlap(anchor.name, f.name) for f in features):
            features.insert(0, anchor)
    if not features:
        features.append(_domain_feature_from_idea(raw_idea))

    # Prefer a stable ordering: critical first, then by appearance.
    features.sort(key=lambda f: (_PRIORITY_RANK.get(f.priority, 9), f.name.lower()))

    spec = IdeaSpec(
        raw_idea=raw_idea,
        title=_derive_title(raw_idea),
        preferred_stack=preferred_stack,
        constraints=_extract_constraints(lowered),
        features=features,
    )
    spec.search_queries = generate_queries(spec, count=4)
    return spec


def apply_requirements(
    idea: str,
    *,
    title: str = "",
    features: Iterable[FeatureRequirement | dict] | None = None,
    preferred_stack: Iterable[str] | None = None,
    constraints: Iterable[str] | None = None,
    search_queries: Iterable[str] | None = None,
) -> IdeaSpec:
    """Build an IdeaSpec from agent-supplied structure, falling back to heuristics.

    Used by the conversational ``define_requirements`` tool so the model can
    refine decomposition before discovery without abandoning the offline path.
    """
    base = decompose_idea(idea)
    resolved_features: list[FeatureRequirement] = []
    if features:
        for item in features:
            if isinstance(item, FeatureRequirement):
                resolved_features.append(item)
            else:
                resolved_features.append(FeatureRequirement.model_validate(item))
    if not resolved_features:
        resolved_features = list(base.features)

    stack = [s for s in (preferred_stack or []) if s] or list(base.preferred_stack)
    constr = [c for c in (constraints or []) if c] or list(base.constraints)
    spec = IdeaSpec(
        raw_idea=idea,
        title=(title.strip() or base.title),
        preferred_stack=stack,
        constraints=constr,
        features=resolved_features,
    )
    if search_queries:
        spec.search_queries = [q.strip() for q in search_queries if q and q.strip()][:5]
    if not spec.search_queries:
        spec.search_queries = generate_queries(spec, count=4)
    return spec


def _language_qualifier(spec: IdeaSpec) -> str:
    for stack in spec.preferred_stack:
        if stack.lower() in {"python", "javascript", "typescript", "go", "rust", "java", "ruby", "php"}:
            return f"language:{stack}"
    return ""


def _query_terms(text: str, *, limit: int = 6) -> list[str]:
    """Content words for GitHub queries - filtered, but not stemmed.

    Stemming turns useful search terms like ``parsing`` into ``pars``, which
    hurts repository discovery. Ranking still uses stemmed ``content_tokens``.
    """
    seen: list[str] = []
    for token in _tokens(text):
        if len(token) < 3 or token in STOPWORDS or token in GENERIC_TERMS:
            continue
        if token not in seen:
            seen.append(token)
        if len(seen) >= limit:
            break
    return seen


def generate_queries(spec: IdeaSpec, count: int = 4) -> list[str]:
    """Generate 3-5 *distinct* GitHub search queries aimed at similar projects."""
    vocab = idea_vocab(spec.raw_idea, spec.title)
    title_terms = (
        " ".join(_query_terms(spec.title, limit=6))
        or " ".join(_tokens(spec.title)[:5])
        or "software"
    )
    lang = _language_qualifier(spec)
    feature_terms = " ".join(
        dict.fromkeys(t for f in spec.features[:3] for t in _query_terms(f.name, limit=4))
    )[:120]
    critical = (
        " ".join(
            dict.fromkeys(t for f in spec.critical_features()[:2] for t in _query_terms(f.name, limit=4))
        )[:120]
        or feature_terms
    )

    templates = [
        f"{title_terms} {lang}".strip(),
        f"{critical} {lang}".strip(),
        f"{title_terms} alternative clone {lang}".strip(),
        f"{title_terms} boilerplate starter template {lang}".strip(),
        f"{feature_terms} {lang}".strip(),
        f"{title_terms} in:name,description {lang}".strip(),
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
    a mediocre but on-topic one purely on stars and recency. Awesome-list style
    names are lightly demoted so real implementations surface first.
    """
    repo_text = f"{candidate.full_name} {candidate.description or ''}"
    relevance = word_similarity(idea_terms, repo_text) if idea_terms else 0.0
    name_lower = candidate.full_name.lower()
    awesome_penalty = 0.15 if "awesome-" in name_lower or name_lower.endswith("/awesome") else 0.0
    return round(
        max(
            0.0,
            0.35 * relevance
            + 0.20 * _recency_score(candidate.pushed_at)
            + 0.20 * _stars_score(candidate.stars)
            + 0.15 * min(1.0, len(candidate.matched_queries) / 3.0)
            + 0.10 * (1.0 if candidate.license_spdx else 0.0)
            - awesome_penalty,
        ),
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
