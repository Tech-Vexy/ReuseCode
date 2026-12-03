"""Lexical similarity: content-word extraction and overlap scoring.

Regression coverage for the failure where "Help me build a simple portfolio
website" surfaced unrelated repositories (e.g. a .NET kernel) as "Use"
candidates: generic fallback keywords like "core"/"domain" used to
substring-match almost any codebase.
"""

from __future__ import annotations

from reusecode.discovery.inspection import _feature_keywords
from reusecode.discovery.search import decompose_idea, generate_queries
from reusecode.evaluation.evidence import classify_features
from reusecode.lexical import content_tokens, idea_vocab, tokens, word_similarity
from reusecode.schemas import InspectionResult

PORTFOLIO_IDEA = "Help me build a simple portfolio website"


def test_content_tokens_drop_request_phrasing_and_generic_terms():
    vocab = content_tokens(PORTFOLIO_IDEA)
    assert "portfolio" in vocab
    assert "website" in vocab
    for filler in ("help", "me", "build", "simple", "a"):
        assert filler not in vocab
    # Software-generic nouns carry no domain signal.
    assert "software" not in content_tokens("a software system platform")


def test_tokens_split_camel_case_and_stem_plurals():
    assert "core" in tokens("CoreKernel")
    assert "kernel" in tokens("CoreKernel")
    assert "report" in tokens("reports")
    assert "student" in tokens("students")


def test_word_similarity_is_overlap_coefficient():
    terms = {"portfolio", "website"}
    assert word_similarity(terms, "My portfolio website built with HTML") == 1.0
    assert word_similarity(terms, "A kernel for auditing domain markers") == 0.0
    assert word_similarity(terms, "portfolio only") == 0.5
    assert word_similarity(set(), "anything") == 0.0


def test_portfolio_queries_use_content_words():
    spec = decompose_idea(PORTFOLIO_IDEA)
    queries = generate_queries(spec, count=4)
    assert queries
    assert any("portfolio" in q and "website" in q for q in queries)
    # No query may be generic filler that shares no content word with the idea.
    vocab = idea_vocab(spec.raw_idea, spec.title)
    for query in queries:
        assert set(query.replace(":", " ").split()) & vocab


def test_fallback_feature_keywords_come_from_the_idea_not_the_name():
    spec = decompose_idea(PORTFOLIO_IDEA)
    # Domain-agnostic decomposition should name the capability from the idea
    # (e.g. "Portfolio site"), never a generic placeholder.
    assert spec.features
    assert all(f.name != "Core domain functionality" for f in spec.features)
    all_keywords = [kw for kws in _feature_keywords(spec).values() for kw in kws]
    assert "portfolio" in all_keywords
    assert "website" in all_keywords or "site" in all_keywords
    for generic in ("core", "domain", "functionality"):
        assert generic not in all_keywords


def test_unrelated_kernel_repo_is_missing_not_covered():
    """The reported bug: CoreKernel.DomainMarkers must not evidence a portfolio site."""
    spec = decompose_idea(PORTFOLIO_IDEA)
    inspection = InspectionResult(
        full_name="ScriptSage001/CoreKernel",
        readme_excerpt="CoreKernel - a kernel for domain markers and auditing.",
        source_snippets={
            "CoreKernel.DomainMarkers/Auditing/IAuditable.cs": (
                "namespace CoreKernel.DomainMarkers.Auditing;\n"
                "public interface IAuditable { void Audit(); }\n"
            ),
            "tests/CoreKernel.Tests/AuditingTests.cs": (
                "namespace CoreKernel.Tests;\n"
                "public class AuditingTests { [Fact] public void Audit() {} }\n"
            ),
        },
        test_files=["tests/CoreKernel.Tests/AuditingTests.cs"],
    )
    fits = classify_features(spec, inspection)
    assert len(fits) == 1
    assert fits[0].status == "Missing"


def test_repo_that_actually_implements_the_idea_is_covered():
    spec = decompose_idea(PORTFOLIO_IDEA)
    inspection = InspectionResult(
        full_name="example/portfolio-site",
        source_snippets={
            "src/portfolio.py": (
                "def build_portfolio(website_sections):\n"
                "    return render_portfolio_page(website_sections)\n"
            )
        },
    )
    fits = classify_features(spec, inspection)
    assert fits[0].status == "Covered"
