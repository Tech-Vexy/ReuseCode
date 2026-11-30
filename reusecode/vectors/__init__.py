"""Semantic codebase memory backed by the Pinecone Sprites Connector.

Stores embeddings of inspected repository evidence so later runs can
(1) rerank candidates by semantic similarity to the idea and
(2) recall previously inspected code across runs.

All operations degrade gracefully: when the Pinecone connector is not granted
to the Sprite (or ``REUSECODE_VECTORS=0``), callers get ``None`` and the
pipeline proceeds without vector memory.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import httpx

from ..config import Settings
from ..connectors.gateway import discover_connector_gateway

__all__ = [
    "VectorError",
    "VectorHit",
    "PineconeVectorClient",
    "build_vector_client",
    "build_vector_backend",
    "cosine_similarity",
]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    return _cosine(a, b)

PINECONE_API_VERSION = "2026-07"


class VectorError(Exception):
    """Raised when the vector backend is unreachable or misconfigured."""


@dataclass
class VectorHit:
    id: str
    score: float
    metadata: dict[str, Any]


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    return dot / (na * nb) if na and nb else 0.0


class PineconeVectorClient:
    """Minimal Pinecone client that routes through the Sprites gateway.

    Uses the Pinecone Inference API (``POST /embed``) for embeddings and the
    index data-plane endpoints for upsert/query. Gateway calls authenticate
    via the Sprite's request signature — no API key is sent.
    """

    name = "pinecone-gateway"

    def __init__(self, settings: Settings, *, client: httpx.AsyncClient | None = None) -> None:
        self._settings = settings
        self._client = client
        self._owns_client = client is None
        self._base_cache: str | None = None
        self._base_resolved = False

    async def _aclient(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self._settings.request_timeout, follow_redirects=True)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and self._owns_client:
            await self._client.aclose()
            self._client = None

    async def _base(self) -> str:
        env_base = self._settings.pinecone_gateway_url
        if env_base:
            return env_base.rstrip("/")
        if not self._base_resolved:
            self._base_resolved = True
            self._base_cache = await discover_connector_gateway("pinecone", client=await self._aclient())
        if self._base_cache:
            return self._base_cache
        raise VectorError(
            "No Pinecone connector gateway found. Add and authorize the Pinecone "
            "connector for this Sprite's access policy, set "
            "REUSECODE_PINECONE_GATEWAY_URL, or disable with REUSECODE_VECTORS=0."
        )

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        client = await self._aclient()
        url = f"{await self._base()}{path}"
        try:
            resp = await client.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            raise VectorError(f"vector request failed: {exc}") from exc
        if resp.status_code >= 400:
            raise VectorError(f"vector HTTP {resp.status_code}: {resp.text[:200]!r}")
        return resp

    # -- embeddings -----------------------------------------------------------
    async def embed(self, texts: list[str], *, input_type: str = "passage") -> list[list[float]]:
        """Embed texts via the Pinecone Inference API."""
        if not texts:
            return []
        resp = await self._request(
            "POST",
            "/embed",
            json={
                "model": self._settings.embedding_model,
                "parameters": {"input_type": input_type},
                "inputs": [{"text": t} for t in texts],
            },
            headers={"X-Pinecone-Api-Version": PINECONE_API_VERSION},
        )
        payload = resp.json()
        # Tolerant parse: EmbeddingsList shapes vary across API versions.
        vectors: list[list[float]] = []
        for container_key in ("data", "embeddings", "vectors"):
            items = payload.get(container_key)
            if isinstance(items, list) and items:
                for item in items:
                    if isinstance(item, dict):
                        values = item.get("values") or item.get("embedding") or item.get("vector")
                        if isinstance(values, list):
                            vectors.append([float(v) for v in values])
                    elif isinstance(item, list):
                        vectors.append([float(v) for v in item])
                if vectors:
                    return vectors[: len(texts)]
        if isinstance(payload, list):
            return [[float(v) for v in item] for item in payload[: len(texts)]]
        raise VectorError(f"unrecognised embed response shape: {str(payload)[:200]}")

    # -- index operations -----------------------------------------------------
    async def upsert(self, vectors: list[dict[str, Any]]) -> int:
        """Upsert ``[{id, values, metadata}]`` records into the index."""
        if not vectors:
            return 0
        await self.ensure_index()
        resp = await self._request(
            "POST",
            f"/indexes/{self._settings.vector_index}/vectors/upsert",
            json={"vectors": vectors},
        )
        payload = resp.json() if resp.content else {}
        if isinstance(payload, dict):
            return int(payload.get("upsertedCount") or payload.get("upserted_count") or len(vectors))
        return len(vectors)

    async def query(self, vector: list[float], *, top_k: int = 5, filter: dict[str, Any] | None = None) -> list[VectorHit]:
        """Query the index for the nearest neighbours of ``vector``."""
        body: dict[str, Any] = {"vector": vector, "topK": top_k, "includeMetadata": True}
        if filter:
            body["filter"] = filter
        resp = await self._request(
            "POST",
            f"/indexes/{self._settings.vector_index}/query",
            json=body,
        )
        payload = resp.json()
        matches = payload.get("matches") or (payload.get("result") or {}).get("matches") or []
        hits: list[VectorHit] = []
        for match in matches:
            if not isinstance(match, dict):
                continue
            hits.append(
                VectorHit(
                    id=str(match.get("id", "")),
                    score=float(match.get("score", match.get("_score", 0.0)) or 0.0),
                    metadata=match.get("metadata") or {},
                )
            )
        return hits

    async def ensure_index(self) -> None:
        """Create the index if missing (best-effort; errors surface on use)."""
        try:
            await self._request("GET", f"/indexes/{self._settings.vector_index}")
            return
        except VectorError:
            pass
        # Dimension is model-dependent; llama-text-embed-v2 uses 1024.
        dimension = 1024 if "llama" in self._settings.embedding_model else 1536
        try:
            await self._request(
                "PUT",
                f"/indexes/{self._settings.vector_index}",
                json={
                    "dimension": dimension,
                    "metric": {"type": "cosine"},
                    "spec": {"serverless": {"cloud": "aws", "region": "us-east-1"}},
                },
            )
        except VectorError:
            # Index may already exist under a different spec, or creation may
            # not be permitted — let the subsequent upsert/query surface it.
            pass


def build_vector_client(settings: Settings, *, client: httpx.AsyncClient | None = None) -> PineconeVectorClient | None:
    """Return a vector client, or ``None`` when the feature is disabled."""
    if not settings.vectors_enabled or settings.offline:
        return None
    return PineconeVectorClient(settings, client=client)


async def build_vector_backend(
    settings: Settings,
    *,
    client: httpx.AsyncClient | None = None,
):
    """Resolve the vector backend: the Pinecone Sprites Connector.

    Returns ``None`` when vectors are disabled, offline, ``vector_backend``
    is ``"off"``, or the Pinecone connector gateway is unreachable — callers
    then run without semantic memory.
    """
    if (
        not settings.vectors_enabled
        or settings.offline
        or settings.vector_backend == "off"
    ):
        return None
    pinecone = PineconeVectorClient(settings, client=client)
    try:
        await pinecone._base()  # probe gateway resolution once
        return pinecone
    except VectorError:
        await pinecone.aclose()
        return None
