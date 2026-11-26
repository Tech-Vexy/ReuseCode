"""Typed contracts shared between the agent, its tools and persistence.

These models are the single source of truth for what flows through the pipeline:
idea -> requirements -> candidates -> inspection -> evaluation -> verdict ->
plan -> implementation. Every tool returns one of these models, so the agent
never has to guess at structure.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

__all__ = [
    "CoverageStatus",
    "EvidenceType",
    "VerdictType",
    "Priority",
    "IndexStatus",
    "FeatureRequirement",
    "IdeaSpec",
    "FeatureFit",
    "RepoEvaluation",
    "RunMetrics",
    "RepoMetadata",
    "RepoFile",
    "ManifestInfo",
    "InspectionResult",
    "DiscoveryCandidate",
    "DiscoveryResult",
    "ReusePlan",
    "ImplementationResult",
    "BaselineComparison",
    "RunReport",
]

CoverageStatus = Literal["Covered", "Partial", "Missing"]
VerdictType = Literal["Use", "Fork", "Combine", "Build", "InsufficientEvidence"]
EvidenceType = Literal["README", "SOURCE", "TEST", "EXECUTION"]
Priority = Literal["critical", "high", "medium", "low"]
IndexStatus = Literal["candidate", "shortlisted", "deeply_inspected", "selected", "rejected"]

_EVIDENCE_RANK: dict[str, int] = {"README": 0, "SOURCE": 1, "TEST": 2, "EXECUTION": 3}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Stage 1 - requirements
# ---------------------------------------------------------------------------
class FeatureRequirement(BaseModel):
    name: str
    description: str = ""
    priority: Priority = "medium"


class IdeaSpec(BaseModel):
    raw_idea: str
    title: str = ""
    preferred_stack: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    features: list[FeatureRequirement] = Field(default_factory=list)
    search_queries: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=_utcnow)

    def critical_features(self) -> list[FeatureRequirement]:
        return [f for f in self.features if f.priority == "critical"]


# ---------------------------------------------------------------------------
# Stage 4/5 - inspection + evidence
# ---------------------------------------------------------------------------
class RepoFile(BaseModel):
    path: str
    size: int | None = None
    kind: Literal["file", "dir", "symlink"] = "file"

    @property
    def name(self) -> str:
        return self.path.rsplit("/", 1)[-1]


class ManifestInfo(BaseModel):
    path: str
    kind: str  # e.g. "pyproject.toml", "requirements.txt", "package.json"
    dependencies: list[str] = Field(default_factory=list)
    raw_excerpt: str = ""


class RepoMetadata(BaseModel):
    full_name: str
    url: str
    description: str | None = None
    primary_language: str | None = None
    stars: int = 0
    forks: int = 0
    open_issues: int = 0
    license_spdx: str | None = None
    default_branch: str = "main"
    size_kb: int = 0
    pushed_at: datetime | None = None
    created_at: datetime | None = None
    archived: bool = False
    topics: list[str] = Field(default_factory=list)
    latest_release: str | None = None
    commit_sha: str | None = None

    @property
    def size_mb(self) -> float:
        return self.size_kb / 1024.0

    def activity_summary(self) -> str:
        if self.pushed_at is None:
            return "No push history available."
        age_days = (_utcnow() - self.pushed_at).days
        if age_days <= 30:
            recency = "active (pushed within 30 days)"
        elif age_days <= 180:
            recency = "maintained (pushed within 6 months)"
        elif age_days <= 730:
            recency = "stale (last push > 6 months ago)"
        else:
            recency = "dormant (last push > 2 years ago)"
        extra = f"; {self.open_issues} open issues"
        if self.latest_release:
            extra += f"; latest release {self.latest_release}"
        return f"{recency}{extra}."


class FeatureFit(BaseModel):
    feature_name: str
    status: CoverageStatus
    evidence_type: EvidenceType
    evidence_location: str
    evidence: str
    limitations: list[str] = Field(default_factory=list)


class InspectionResult(BaseModel):
    full_name: str
    commit_sha: str | None = None
    default_branch: str = "main"
    readme_excerpt: str = ""
    license_spdx: str | None = None
    license_warning: str | None = None
    tree: list[RepoFile] = Field(default_factory=list)
    manifests: list[ManifestInfo] = Field(default_factory=list)
    languages: dict[str, int] = Field(default_factory=dict)
    entrypoints: list[str] = Field(default_factory=list)
    docs_files: list[str] = Field(default_factory=list)
    test_files: list[str] = Field(default_factory=list)
    install_instructions: str = ""
    build_instructions: str = ""
    source_snippets: dict[str, str] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)

    def file_paths(self) -> list[str]:
        return [f.path for f in self.tree if f.kind == "file"]


class RepoEvaluation(BaseModel):
    full_name: str
    url: str
    commit_sha: str | None = None
    license_spdx: str | None = None
    license_warning: str | None = None
    activity_summary: str = ""
    stack_match: str = ""
    runnability_notes: str = ""
    extensibility_notes: str = ""
    feature_breakdown: list[FeatureFit] = Field(default_factory=list)
    verdict: VerdictType = "InsufficientEvidence"
    verdict_rationale: str = ""
    score: float = 0.0
    score_breakdown: dict[str, float] = Field(default_factory=dict)
    risks: list[str] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)
    index_status: IndexStatus = "candidate"

    def coverage_ratio(self) -> float:
        if not self.feature_breakdown:
            return 0.0
        weights = {"Covered": 1.0, "Partial": 0.5, "Missing": 0.0}
        return sum(weights[f.status] for f in self.feature_breakdown) / len(self.feature_breakdown)

    @staticmethod
    def evidence_rank(evidence: EvidenceType) -> int:
        return _EVIDENCE_RANK[evidence]


class DiscoveryCandidate(BaseModel):
    full_name: str
    url: str
    description: str | None = None
    stars: int = 0
    primary_language: str | None = None
    pushed_at: datetime | None = None
    license_spdx: str | None = None
    score_hint: float = 0.0
    matched_queries: list[str] = Field(default_factory=list)

    @property
    def owner(self) -> str:
        return self.full_name.split("/", 1)[0]


class DiscoveryResult(BaseModel):
    idea_title: str
    queries: list[str] = Field(default_factory=list)
    raw_candidates: int = 0
    deduplicated: int = 0
    candidates: list[DiscoveryCandidate] = Field(default_factory=list)
    shortlist: list[str] = Field(default_factory=list)
    deep_inspection: list[str] = Field(default_factory=list)
    search_errors: list[str] = Field(default_factory=list)
    connector_verified: bool = False


# ---------------------------------------------------------------------------
# Stage 6/7 - plan + implementation + metrics
# ---------------------------------------------------------------------------
class ReusePlan(BaseModel):
    idea_title: str
    raw_idea: str
    recommended_verdict: VerdictType
    recommended_repository: str | None = None
    recommended_commit: str | None = None
    summary: str = ""
    feature_coverage: list[FeatureFit] = Field(default_factory=list)
    evaluations: list[RepoEvaluation] = Field(default_factory=list)
    missing_features: list[str] = Field(default_factory=list)
    license_implications: str = ""
    risks: list[str] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=_utcnow)


class ImplementationResult(BaseModel):
    repository: str
    commit_before: str | None = None
    commit_after: str | None = None
    baseline_build: bool = False
    baseline_tests_passed: int = 0
    baseline_tests_failed: int = 0
    implemented_feature: str = ""
    files_changed: list[str] = Field(default_factory=list)
    lines_added: int = 0
    tests_passed: int = 0
    tests_failed: int = 0
    build_success: bool = False
    working_result: bool = False
    notes: list[str] = Field(default_factory=list)


class RunMetrics(BaseModel):
    idea_title: str
    mode: Literal["from_scratch", "reusecode"]
    input_tokens: int = 0
    output_tokens: int = 0
    wall_clock_seconds: float = 0.0
    api_cost: float | None = None
    lines_of_code_written: int = 0
    reused_lines_of_code: int = 0
    build_success: bool = False
    tests_passed: int = 0
    tests_failed: int = 0
    manual_interventions: int = 0
    working_result: bool = False
    recorded_at: datetime = Field(default_factory=_utcnow)


class BaselineComparison(BaseModel):
    idea_title: str
    from_scratch: RunMetrics | None = None
    reusecode: RunMetrics | None = None

    def time_to_working_result(self) -> dict[str, float | None]:
        return {
            "from_scratch": self.from_scratch.wall_clock_seconds if self.from_scratch else None,
            "reusecode": self.reusecode.wall_clock_seconds if self.reusecode else None,
        }


class RunReport(BaseModel):
    """Everything a single end-to-end run produced."""

    idea: str
    spec: IdeaSpec
    discovery: DiscoveryResult
    evaluations: list[RepoEvaluation] = Field(default_factory=list)
    plan: ReusePlan | None = None
    implementation: ImplementationResult | None = None
    metrics: RunMetrics | None = None
    connector_status: dict = Field(default_factory=dict)
    plan_path: str | None = None
    artifacts: dict[str, str] = Field(default_factory=dict)
