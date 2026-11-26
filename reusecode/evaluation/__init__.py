"""Stage 5 - evaluation: evidence collection and repository scoring."""

from .evidence import classify_feature, classify_features, evidence_summary
from .scoring import (
    choose_recommendation,
    decide_verdict,
    evaluate_repository,
    weighted_coverage,
)

__all__ = [
    "classify_feature",
    "classify_features",
    "evidence_summary",
    "choose_recommendation",
    "decide_verdict",
    "evaluate_repository",
    "weighted_coverage",
]
