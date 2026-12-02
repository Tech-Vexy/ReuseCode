"""Lexical (word-overlap) similarity helpers.

A cheap, deterministic stand-in for semantic search: content-word overlap
between the idea text and repository text. Used for query generation,
candidate ranking and evidence gating so that generic software terms
("system", "core", "management", ...) cannot carry an unrelated repository
to a high score on their own.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

__all__ = [
    "STOPWORDS",
    "GENERIC_TERMS",
    "tokens",
    "content_tokens",
    "word_similarity",
    "idea_vocab",
]

# Splits camelCase/PascalCase so "CoreKernel" yields "core" and "kernel".
_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_TOKEN_RE = re.compile(r"[a-z0-9]+")

# Function words and request phrasing ("help me build a ...") that carry no
# domain signal.
STOPWORDS = frozenset(
    """
    a an the and or but if then else when while because as until unless although
    though since so than too very just about above across after against along
    among around at before behind below beneath beside between beyond by down
    during except for from in inside into like near of off on onto out outside
    over past per through throughout to toward towards under underneath up upon
    with within without
    i me my mine we us our ours you your yours he him his she her hers it its
    they them their theirs this that these those there here where when why how
    what which who whom whose am is are was were be been being have has had
    having do does did doing done will would shall should can could may might
    must ought
    help helps please want wants wanted need needs needed like likes love loves
    build builds built make makes made create creates created get gets got give
    gives given take takes use uses used using new simple easy quick small big
    free best good nice clean modern robust thing things something anything
    everything nothing way ways kind sort type types example sample demo test
    testing idea ideas really quite also even still yet already always never
    sometimes often usually actually basically literally maybe perhaps probably
    sure okay ok hi hello hey thanks thank yes yeah nope nah wanna gonna gotta
    dont doesnt didnt isnt arent wasnt werent wont wouldnt couldnt shouldnt
    cant cannot lets let us see look find know let
    first single another other others such only own same different much many
    few less least more most some any all each every both based per via vs etc
    """.split()
)

# Nouns/adjectives so generic that nearly every software repository matches
# them; kept out of queries, keywords and similarity vocabularies.
GENERIC_TERMS = frozenset(
    """
    software system systems platform platforms application applications app apps
    tool tools project projects framework frameworks library libraries module
    modules package packages service services solution solutions management
    manager core domain domains functionality feature features component
    components base basic general common standard default custom data
    information web program programs code coding server servers client clients
    open source engine engines extension extensions plugin plugins addon addons
    operation operations handling handler handlers logic layer layers
    """.split()
)


def _stem(token: str) -> str:
    """Very light suffix stripping so plurals/gerunds line up.

    Applied symmetrically to both sides of a comparison, so it only needs to
    be consistent, not linguistically correct.
    """
    if len(token) > 5 and token.endswith("ing"):
        token = token[:-3]
    if len(token) > 4 and token.endswith("s") and not token.endswith("ss"):
        token = token[:-1]
    return token


def tokens(text: str) -> list[str]:
    """All normalized word tokens (camelCase split, stemmed, lowercased)."""
    spaced = _CAMEL_RE.sub(" ", text)
    return [_stem(t) for t in _TOKEN_RE.findall(spaced.lower())]


def content_tokens(text: str, *, limit: int | None = None) -> list[str]:
    """Distinct content-bearing tokens: no stopwords, generics or short tokens."""
    seen: list[str] = []
    for token in tokens(text):
        if len(token) < 3 or token in STOPWORDS or token in GENERIC_TERMS:
            continue
        if token not in seen:
            seen.append(token)
    return seen[:limit] if limit is not None else seen


def word_similarity(query_terms: Iterable[str], text: str) -> float:
    """Fraction of ``query_terms`` that appear in ``text`` (overlap coefficient).

    ``query_terms`` are compared as a set, so each distinct idea word counts at
    most once. Returns 0.0 for empty input.
    """
    terms = {_stem(t.lower()) for t in query_terms if t}
    if not terms:
        return 0.0
    haystack = set(tokens(text))
    return sum(1 for term in terms if term in haystack) / len(terms)


def idea_vocab(*texts: str) -> set[str]:
    """Union of the content tokens across the given texts (idea, title, ...)."""
    vocab: set[str] = set()
    for text in texts:
        vocab.update(content_tokens(text))
    return vocab
