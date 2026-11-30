"""Tests for the optional Pinecone vector-memory stage.

Everything runs offline: the Pinecone client is exercised through
``httpx.MockTransport`` and the agent integration uses a fake vector backend.
"""

from __future__ import annotations

import httpx
import pytest

from reusecode.agent import ReuseCodeAgent
from reusecode.config import Settings, WorkspacePaths
from reusecode.connectors.gateway import _extract_connector_gateway, discover_connector_gateway
from reusecode.connectors.github import FixtureGitHubConnector
from reusecode.schemas import IdeaSpec, RepoEvaluation
from reusecode.vectors import (
    PineconeVectorClient,
    VectorError,
    VectorHit,
    build_vector_client,
    cosine_similarity,
)

GATEWAY_PAYLOAD = {
    "available": [{"provider": "pinecone", "display_name": "Pinecone"}],
    "connections": [
        {
            "provider": "pinecone",
            "gateway_base_url": "https://api.sprites.dev/v1/gateway/pinecone/abc123",
            "manage_url": "https://sprites.dev/account/org/connectors/abc123",
        }
    ],
}


def _settings(**overrides) -> Settings:
    base: dict[str, object] = {"offline": True, "vectors_enabled": True}
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# gateway discovery (generic provider)
# ---------------------------------------------------------------------------
def test_extract_connector_gateway_pinecone():
    assert _extract_connector_gateway(GATEWAY_PAYLOAD, "pinecone") == (
        "https://api.sprites.dev/v1/gateway/pinecone/abc123"
    )
    assert _extract_connector_gateway(GATEWAY_PAYLOAD, "github") is None


async def test_discover_connector_gateway_live_shape():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/gateway/list"
        # The Accept header must be neutral; provider-specific Accept values
        # are rejected by the gateway with 406.
        assert "github" not in request.headers.get("accept", "")
        return httpx.Response(200, json=GATEWAY_PAYLOAD)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        url = await discover_connector_gateway("pinecone", client=client)
    assert url == "https://api.sprites.dev/v1/gateway/pinecone/abc123"


async def test_discover_connector_gateway_not_in_sprite():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": "not a sprite"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        assert await discover_connector_gateway("pinecone", client=client) is None


# ---------------------------------------------------------------------------
# PineconeVectorClient
# ---------------------------------------------------------------------------
def _pc_client(handler, **overrides) -> PineconeVectorClient:
    transport = httpx.MockTransport(handler)
    client = PineconeVectorClient(
        _settings(offline=False, pinecone_gateway_url="https://gw.test", **overrides),
        client=httpx.AsyncClient(transport=transport),
    )
    return client


async def test_embed_request_and_response():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["api_version"] = request.headers.get("x-pinecone-api-version")
        seen["body"] = request.read()
        return httpx.Response(200, json={"data": [{"values": [0.1, 0.2, 0.3]}], "usage": {"total_tokens": 5}})

    pc = _pc_client(handler)
    vecs = await pc.embed(["hello world"], input_type="query")
    assert vecs == [[0.1, 0.2, 0.3]]
    assert seen["path"] == "/embed"
    assert seen["api_version"]
    assert b'"input_type": "query"' in seen["body"] or b'"input_type":"query"' in seen["body"]
    await pc.aclose()


async def test_embed_empty_texts():
    pc = _pc_client(lambda r: httpx.Response(500))
    assert await pc.embed([]) == []
    await pc.aclose()


async def test_upsert_and_query_paths():
    paths = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append((request.method, request.url.path))
        if request.url.path.endswith("/vectors/upsert"):
            return httpx.Response(200, json={"upsertedCount": 2})
        if request.url.path.endswith("/query"):
            return httpx.Response(
                200,
                json={"matches": [{"id": "r@abc", "score": 0.9, "metadata": {"repo": "o/r"}}]},
            )
        # ensure_index GET
        return httpx.Response(200, json={"name": "reusecode-evidence"})

    pc = _pc_client(handler)
    count = await pc.upsert([{"id": "a", "values": [0.1], "metadata": {}}, {"id": "b", "values": [0.2], "metadata": {}}])
    assert count == 2
    hits = await pc.query([0.1, 0.2], top_k=3)
    assert hits == [VectorHit(id="r@abc", score=0.9, metadata={"repo": "o/r"})]
    assert ("POST", "/indexes/reusecode-evidence/vectors/upsert") in paths
    assert ("POST", "/indexes/reusecode-evidence/query") in paths
    await pc.aclose()


async def test_vector_error_on_http_failure():
    pc = _pc_client(lambda r: httpx.Response(500, json={"error": "boom"}))
    with pytest.raises(VectorError):
        await pc.embed(["x"])
    await pc.aclose()


async def test_base_prefers_env_then_discovery():
    # env URL short-circuits discovery
    pc = _pc_client(lambda r: httpx.Response(200, json={"data": [{"values": [1.0]}]}))
    assert await pc._base() == "https://gw.test"
    await pc.aclose()

    # no env -> discovery via gateway/list on the shared client
    settings = _settings(offline=False, pinecone_gateway_url="")
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/gateway/list":
            return httpx.Response(200, json=GATEWAY_PAYLOAD)
        return httpx.Response(200, json={"data": [{"values": [1.0]}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        pc2 = PineconeVectorClient(settings, client=http)
        vecs = await pc2.embed(["x"])
        assert vecs == [[1.0]]
        assert pc2._base_cache == "https://api.sprites.dev/v1/gateway/pinecone/abc123"


def test_build_vector_client_gating():
    assert build_vector_client(_settings(offline=True)) is None
    assert build_vector_client(_settings(offline=False, vectors_enabled=False)) is None
    assert build_vector_client(_settings(offline=False)) is not None


def test_cosine_similarity():
    assert cosine_similarity([1, 0], [1, 0]) == pytest.approx(1.0)
    assert cosine_similarity([1, 0], [0, 1]) == pytest.approx(0.0)
    assert cosine_similarity([], [1]) == 0.0


# ---------------------------------------------------------------------------
# agent integration
# ---------------------------------------------------------------------------
class FakeVectors:
    name = "fake"

    def __init__(self, hits: list[VectorHit] | None = None, vec=(1.0, 0.0, 0.0)) -> None:
        self.hits = hits or []
        self.vec = vec
        self.upserted: list[dict] = []
        self.queries = 0

    async def embed(self, texts, *, input_type="passage"):
        return [list(self.vec) for _ in texts]

    async def query(self, vector, *, top_k=5, filter=None):
        self.queries += 1
        return self.hits[:top_k]

    async def upsert(self, vectors):
        self.upserted.extend(vectors)
        return len(vectors)

    async def aclose(self):
        pass


def _make_agent(tmp_path, vectors) -> ReuseCodeAgent:
    settings = _settings(offline=True)
    paths = WorkspacePaths(root=tmp_path / "work")
    paths.ensure()
    agent = ReuseCodeAgent(
        settings=settings,
        paths=paths,
        connector=FixtureGitHubConnector(),
    )
    agent._vectors = vectors
    agent._vector_dead = False
    return agent


async def test_vector_recall_returns_indexed_repos(tmp_path):
    fake = FakeVectors(hits=[VectorHit(id="x", score=0.9, metadata={"repo": "acme/widgets"})])
    agent = _make_agent(tmp_path, fake)
    spec = IdeaSpec(raw_idea="a habit tracker", title="habit tracker", features=[])
    recalled = await agent._vector_recall(spec, exclude={"other/repo"})
    assert recalled == ["acme/widgets"]
    assert agent._idea_vector == [1.0, 0.0, 0.0]


async def test_vector_recall_excludes_shortlist(tmp_path):
    fake = FakeVectors(
        hits=[
            VectorHit(id="a", score=0.9, metadata={"repo": "acme/one"}),
            VectorHit(id="b", score=0.8, metadata={"repo": "acme/two"}),
        ]
    )
    agent = _make_agent(tmp_path, fake)
    spec = IdeaSpec(raw_idea="x", title="x", features=[])
    recalled = await agent._vector_recall(spec, exclude={"acme/one"})
    assert recalled == ["acme/two"]


async def test_rerank_applies_bounded_bonus_and_records(tmp_path):
    fake = FakeVectors()
    agent = _make_agent(tmp_path, fake)
    spec = IdeaSpec(raw_idea="a habit tracker", title="habit tracker", features=[])
    evaluation = RepoEvaluation(
        full_name="acme/widgets",
        url="https://github.com/acme/widgets",
        verdict="Use",
        score=50.0,
        score_breakdown={"functional_fit": 50.0},
    )
    await agent._vector_rerank_and_record(spec, [evaluation])
    # identical unit vectors -> cosine 1 -> sim01 1 -> bonus 5.0
    assert evaluation.score == pytest.approx(55.0)
    assert evaluation.score_breakdown["semantic_fit"] == pytest.approx(5.0)
    assert "Semantic similarity" in evaluation.verdict_rationale
    assert len(fake.upserted) == 1
    record = fake.upserted[0]
    assert record["metadata"]["repo"] == "acme/widgets"
    assert record["id"].startswith("acme/widgets@")


async def test_rerank_noop_without_vectors(tmp_path):
    agent = _make_agent(tmp_path, FakeVectors())
    agent._vectors = None
    evaluation = RepoEvaluation(full_name="a/b", url="u", score=10.0)
    await agent._vector_rerank_and_record(IdeaSpec(raw_idea="i"), [evaluation])
    assert evaluation.score == 10.0


async def test_vector_failure_disables_stage(tmp_path):
    class Exploding(FakeVectors):
        async def embed(self, texts, *, input_type="passage"):
            raise VectorError("no connector")

    agent = _make_agent(tmp_path, Exploding())
    spec = IdeaSpec(raw_idea="i", title="i", features=[])
    assert await agent._vector_recall(spec, set()) == []
    assert agent._vector_dead is True
    evaluation = RepoEvaluation(full_name="a/b", url="u", score=10.0)
    await agent._vector_rerank_and_record(spec, [evaluation])
    assert evaluation.score == 10.0
