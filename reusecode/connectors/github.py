"""GitHub access for ReuseCode.

Two interchangeable backends implement :class:`GitHubConnector`:

``SpritesGitHubConnector``
    Talks to the Sprites GitHub Connector *gateway*. The gateway holds the
    GitHub credential, so the Sprite never sees it. ``verify()`` probes the
    routes we actually depend on and reports which ones the gateway forwards -
    the plan explicitly warns against assuming every endpoint is proxied.

``FixtureGitHubConnector``
    Fully offline, deterministic backend backed by bundled fixtures. Used by
    the test-suite and by demos that run without connectivity.

Safety rules honoured here:

* Repository content is untrusted data. Nothing returned by this module is
  ever interpreted as an instruction; callers receive opaque strings.
* Only bounded HTTP retries with exponential backoff and jitter. ``Retry-After``
  and ``X-RateLimit-Reset`` are honoured; rate-limit 403s are retried while a
  genuine "access denied" 403 fails fast.
* No credential is written to disk (see :mod:`reusecode.memory.store`).
"""

from __future__ import annotations

import asyncio
import base64
import random
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any, Protocol, runtime_checkable

import httpx
from pydantic import BaseModel, Field

from ..config import Settings
from ..schemas import RepoMetadata
from .gateway import GATEWAY_LIST_URL, _extract_connector_gateway, discover_connector_gateway

__all__ = [
    "ConnectorError",
    "ConnectorStatus",
    "GitHubConnector",
    "RepoConnector",
    "SpritesGitHubConnector",
    "FixtureGitHubConnector",
    "build_connector",
    "parse_repo_metadata",
    "discover_github_gateway",
    "GATEWAY_LIST_URL",
]

# Upper bound for a wait derived from GitHub's ``X-RateLimit-Reset`` header, so a
# hostile or misconfigured value cannot stall a run for an unbounded time.
_MAX_RESET_WAIT = 60.0


class ConnectorError(RuntimeError):
    """Raised when the connector cannot satisfy a request after retries."""


class ConnectorStatus(BaseModel):
    """Result of probing connector reachability and route support."""

    backend: str
    reachable: bool = False
    authenticated: bool = False
    credential_location: str = "gateway"
    routes: dict[str, bool] = Field(default_factory=dict)
    rate_limit: dict[str, Any] = Field(default_factory=dict)
    detail: str = ""

    def supports(self, route: str) -> bool:
        return bool(self.routes.get(route, False))


@runtime_checkable
class RepoConnector(Protocol):
    """The minimal repository-hosting surface ReuseCode depends on.

    Implemented by the GitHub backend, the Bitbucket backend (which translates
    Bitbucket responses into this GitHub-shaped contract) and the composite
    multi-provider connector.
    """

    name: str

    async def verify(self) -> ConnectorStatus: ...

    async def search_repositories(self, query: str, per_page: int = 8) -> list[dict[str, Any]]: ...

    async def get_repository(self, full_name: str) -> dict[str, Any]: ...

    async def list_tree(self, full_name: str, ref: str, recursive: bool = True) -> list[dict[str, Any]]: ...

    async def get_file_text(self, full_name: str, path: str, ref: str | None = None) -> str | None: ...

    async def list_releases(self, full_name: str, per_page: int = 3) -> list[dict[str, Any]]: ...

    async def get_commit_sha(self, full_name: str, ref: str) -> str | None: ...


# Backward-compatible alias: the protocol was GitHub-specific before the
# Bitbucket connector generalized it.
GitHubConnector = RepoConnector


def parse_repo_metadata(payload: dict[str, Any]) -> RepoMetadata:
    """Normalise a raw GitHub repository payload into :class:`RepoMetadata`."""
    license_block = payload.get("license") or {}
    return RepoMetadata(
        full_name=payload["full_name"],
        url=payload.get("html_url") or f"https://github.com/{payload['full_name']}",
        description=payload.get("description"),
        primary_language=payload.get("language"),
        stars=int(payload.get("stargazers_count") or 0),
        forks=int(payload.get("forks_count") or 0),
        open_issues=int(payload.get("open_issues_count") or 0),
        license_spdx=(license_block.get("spdx_id") or None),
        default_branch=payload.get("default_branch") or "main",
        size_kb=int(payload.get("size") or 0),
        pushed_at=payload.get("pushed_at"),
        created_at=payload.get("created_at"),
        archived=bool(payload.get("archived")),
        topics=list(payload.get("topics") or []),
    )


class _HttpConnector:
    """Shared HTTP plumbing: retries, backoff, auth headers."""

    name = "http"

    def __init__(self, settings: Settings, *, client: httpx.AsyncClient | None = None) -> None:
        self._settings = settings
        self._client = client
        self._owns_client = client is None
        self._last_response: httpx.Response | None = None

    async def _aclient(self) -> httpx.AsyncClient:
        if self._client is None:
            headers = {"Accept": "application/vnd.github+json", "User-Agent": self._settings.git_user_agent}
            self._client = httpx.AsyncClient(
                headers=headers, timeout=self._settings.request_timeout, follow_redirects=True
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and self._owns_client:
            await self._client.aclose()
            self._client = None

    def _auth_headers(self) -> dict[str, str]:
        token = self._settings.github_token
        return {"Authorization": f"Bearer {token}"} if token else {}

    async def _get(self, url: str, params: dict[str, Any] | None = None) -> httpx.Response:
        client = await self._aclient()
        headers = self._auth_headers()
        attempts = self._settings.max_retries + 1
        last_exc: Exception | None = None
        for attempt in range(attempts):
            resp: httpx.Response | None = None
            try:
                resp = await client.get(url, params=params, headers=headers)
            except httpx.HTTPError as exc:  # network-level
                last_exc = exc
            else:
                self._last_response = resp
                if resp.status_code < 400:
                    return resp
                if self._is_retryable(resp):
                    # Transient (5xx) or throttling (rate limit): back off and retry.
                    last_exc = ConnectorError(self._describe(resp, url))
                else:
                    # A genuine client error (bad params, denied access, missing
                    # repository) will not improve on retry - fail fast with context.
                    raise ConnectorError(self._describe(resp, url))
            if attempt < attempts - 1:
                await asyncio.sleep(self._retry_delay(resp, attempt))
        raise ConnectorError(f"request failed after {attempts} attempts: {last_exc}")

    @staticmethod
    def _rate_limited(resp: httpx.Response) -> bool:
        """True when a 403/429 is GitHub throttling rather than a real denial.

        A plain 403 can mean "insufficient scope", which retrying will not fix, so
        we only treat it as retryable when GitHub's own rate-limit signals are
        present (exhausted quota, ``Retry-After``, or a rate-limit body).
        """
        if resp.status_code == 429:
            return True
        if resp.status_code != 403:
            return False
        if resp.headers.get("X-RateLimit-Remaining") == "0":
            return True
        if resp.headers.get("Retry-After"):
            return True
        body = (resp.text or "").lower()
        return "rate limit" in body or "abuse" in body

    def _is_retryable(self, resp: httpx.Response) -> bool:
        return resp.status_code >= 500 or self._rate_limited(resp)

    def _describe(self, resp: httpx.Response, url: str) -> str:
        """Build an actionable error message for a failed response."""
        if self._rate_limited(resp):
            reset = resp.headers.get("X-RateLimit-Reset")
            suffix = f"; resets at epoch {reset}" if reset else ""
            return f"HTTP {resp.status_code} for {url}: rate limited{suffix}"
        if resp.status_code == 403:
            return f"HTTP 403 for {url}: access denied (check the gateway/token scopes)"
        if resp.status_code == 404:
            return f"HTTP 404 for {url}: not found"
        return f"HTTP {resp.status_code} for {url}: {resp.text[:200]}"

    def _retry_delay(self, resp: httpx.Response | None, attempt: int) -> float:
        if resp is not None:
            retry_after = resp.headers.get("Retry-After")
            if retry_after:
                try:
                    return min(max(0.0, float(retry_after)), _MAX_RESET_WAIT)
                except ValueError:
                    try:
                        retry_at = parsedate_to_datetime(retry_after)
                        if retry_at.tzinfo is None:
                            retry_at = retry_at.replace(tzinfo=UTC)
                        delay = (retry_at - datetime.now(UTC)).total_seconds()
                        return min(max(0.0, delay), _MAX_RESET_WAIT)
                    except (TypeError, ValueError, OverflowError):
                        pass
            # GitHub signals rate limits with an absolute reset timestamp.
            reset = resp.headers.get("X-RateLimit-Reset")
            if reset and self._rate_limited(resp):
                try:
                    wait = float(reset) - time.time()
                    if wait > 0:
                        return min(wait, _MAX_RESET_WAIT)
                except ValueError:
                    pass
        # Exponential backoff with full jitter, so parallel runs do not stampede.
        base = self._settings.backoff_base * (2**attempt)
        return base + random.uniform(0.0, self._settings.backoff_base)

    def _rate_limit_snapshot(self) -> dict[str, Any]:
        """Expose the most recent response's rate-limit headers (for ``verify``)."""
        resp = self._last_response
        if resp is None:
            return {}
        snapshot: dict[str, Any] = {}
        for header, key in (
            ("X-RateLimit-Limit", "limit"),
            ("X-RateLimit-Remaining", "remaining"),
            ("X-RateLimit-Reset", "reset"),
            ("X-RateLimit-Used", "used"),
        ):
            value = resp.headers.get(header)
            if value is not None:
                snapshot[key] = value
        return snapshot

    async def search_repositories(self, query: str, per_page: int = 8) -> list[dict[str, Any]]:
        url = f"{await self._base()}/search/repositories"
        resp = await self._get(url, params={"q": query, "per_page": per_page, "sort": "stars", "order": "desc"})
        return list(resp.json().get("items") or [])

    async def get_repository(self, full_name: str) -> dict[str, Any]:
        resp = await self._get(f"{await self._base()}/repos/{full_name}")
        return dict(resp.json())

    async def list_tree(self, full_name: str, ref: str, recursive: bool = True) -> list[dict[str, Any]]:
        resp = await self._get(
            f"{await self._base()}/repos/{full_name}/git/trees/{ref}",
            params={"recursive": "1" if recursive else "0"},
        )
        return list(resp.json().get("tree") or [])

    async def get_file_text(self, full_name: str, path: str, ref: str | None = None) -> str | None:
        params = {"ref": ref} if ref else None
        try:
            resp = await self._get(f"{await self._base()}/repos/{full_name}/contents/{path}", params=params)
        except ConnectorError:
            return None
        payload = resp.json()
        if isinstance(payload, list):
            return None
        content = payload.get("content")
        if not content:
            return None
        try:
            return base64.b64decode(content).decode("utf-8", errors="replace")
        except (ValueError, TypeError):
            return None

    async def list_releases(self, full_name: str, per_page: int = 3) -> list[dict[str, Any]]:
        try:
            resp = await self._get(f"{await self._base()}/repos/{full_name}/releases", params={"per_page": per_page})
        except ConnectorError:
            return []
        return list(resp.json() or [])

    async def _base(self) -> str:
        raise NotImplementedError

    async def get_commit_sha(self, full_name: str, ref: str) -> str | None:
        try:
            resp = await self._get(f"{await self._base()}/repos/{full_name}/commits/{ref}")
        except ConnectorError:
            return None
        return resp.json().get("sha")


def _extract_github_gateway(payload: Any) -> str | None:
    """Pull the GitHub connector's gateway URL out of a ``gateway/list`` payload."""
    return _extract_connector_gateway(payload, "github")


async def discover_github_gateway(client: httpx.AsyncClient | None = None) -> str | None:
    """Discover the GitHub connector's gateway URL from inside a Sprite.

    Returns ``None`` when not running inside a Sprite (or when no GitHub
    connector is granted), in which case callers should fall back to
    ``REUSECODE_GITHUB_GATEWAY_URL``.
    """
    return await discover_connector_gateway("github", client=client)


class SpritesGitHubConnector(_HttpConnector):
    """Routes GitHub requests through the Sprites Connector gateway.

    The gateway URL is resolved in order:

    1. ``REUSECODE_GITHUB_GATEWAY_URL`` (explicit override, e.g. copied from the
       connector detail page).
    2. Auto-discovery via ``GET /v1/gateway/list`` - which only works when
       ReuseCode itself runs inside a Sprite, since the gateway authenticates
       the caller by Fly.io request signature.

    ReuseCode never stores a GitHub token for this path; the gateway holds the
    credential.
    """

    name = "sprites-gateway"

    def __init__(self, settings: Settings, *, client: httpx.AsyncClient | None = None) -> None:
        super().__init__(settings, client=client)
        self._gateway_cache: str | None = None
        self._gateway_resolved = False

    async def _base(self) -> str:
        env_base = self._settings.github_gateway_url
        if env_base:
            return env_base.rstrip("/")
        if not self._gateway_resolved:
            self._gateway_resolved = True
            self._gateway_cache = await discover_github_gateway(await self._aclient())
        if self._gateway_cache:
            return self._gateway_cache
        if self._settings.github_token:
            # Local development: no gateway was discovered, but a personal token
            # is available, so call api.github.com directly.
            return self._settings.github_api_base.rstrip("/")
        raise ConnectorError(
            "No GitHub connector gateway found. Either run ReuseCode inside a "
            "Sprite with the GitHub connector granted (auto-discovery via "
            "/v1/gateway/list), set REUSECODE_GITHUB_GATEWAY_URL to the "
            "connector's gateway URL, set REUSECODE_GITHUB_TOKEN for local "
            "development, or run with REUSECODE_OFFLINE=1."
        )

    async def verify(self) -> ConnectorStatus:
        status = ConnectorStatus(
            backend=self.name,
            credential_location="gateway" if self._settings.github_gateway_url else "direct token",
            authenticated=bool(self._settings.github_token),
        )
        try:
            await self.get_repository("octocat/Hello-World")
            status.reachable = True
            # Gateway calls authenticate via the Sprite's request signature,
            # not a token, so reachability implies authentication here.
            status.authenticated = True
            status.routes["repos"] = True
        except ConnectorError as exc:
            return status.model_copy(update={"detail": str(exc), "rate_limit": self._rate_limit_snapshot()})

        probes = {
            "search": lambda: self.search_repositories("language:python", per_page=1),
            "trees": lambda: self.list_tree("octocat/Hello-World", "master", recursive=False),
            "contents": lambda: self.get_file_text("octocat/Hello-World", "README"),
            "releases": lambda: self.list_releases("octocat/Hello-World", per_page=1),
        }
        for route, probe in probes.items():
            try:
                await probe()
                status.routes[route] = True
            except ConnectorError:
                status.routes[route] = False
        status.detail = "route probe complete"
        status.rate_limit = self._rate_limit_snapshot()
        return status


class FixtureGitHubConnector:
    """Deterministic offline backend used by tests and disconnected demos."""

    name = "fixtures"

    def __init__(self, fixtures: dict[str, Any] | None = None) -> None:
        if fixtures is None:
            from ..fixtures.offline_github import FIXTURES

            fixtures = FIXTURES
        self._fixtures = fixtures

    async def verify(self) -> ConnectorStatus:
        return ConnectorStatus(
            backend=self.name,
            reachable=True,
            authenticated=False,
            credential_location="none (offline fixtures)",
            routes={"repos": True, "search": True, "trees": True, "contents": True, "releases": True},
            detail="offline fixture backend",
        )

    async def search_repositories(self, query: str, per_page: int = 8) -> list[dict[str, Any]]:
        terms = [t for t in _tokenize(query) if not _is_qualifier(t)]
        results: list[tuple[int, dict[str, Any]]] = []
        for repo in self._fixtures["repos"].values():
            haystack = " ".join(
                [repo["full_name"], repo.get("description") or "", " ".join(repo.get("topics") or [])]
            ).lower()
            hits = sum(1 for term in terms if term in haystack)
            if hits == 0 and terms:
                continue
            results.append((hits, repo))
        results.sort(key=lambda item: (item[0], item[1].get("stargazers_count", 0)), reverse=True)
        return [repo for _, repo in results][:per_page]

    async def get_repository(self, full_name: str) -> dict[str, Any]:
        repo = self._fixtures["repos"].get(full_name)
        if repo is None:
            raise ConnectorError(f"fixture repository not found: {full_name}")
        return dict(repo)

    async def list_tree(self, full_name: str, ref: str, recursive: bool = True) -> list[dict[str, Any]]:
        tree = self._fixtures["trees"].get(full_name, [])
        return [dict(item) for item in tree]

    async def get_file_text(self, full_name: str, path: str, ref: str | None = None) -> str | None:
        return self._fixtures["files"].get(full_name, {}).get(path)

    async def list_releases(self, full_name: str, per_page: int = 3) -> list[dict[str, Any]]:
        return [dict(r) for r in self._fixtures.get("releases", {}).get(full_name, [])][:per_page]

    async def get_commit_sha(self, full_name: str, ref: str) -> str | None:
        return self._fixtures.get("commit_shas", {}).get(full_name)

    async def aclose(self) -> None:  # parity with the HTTP backend
        return None


def _tokenize(text: str) -> list[str]:
    return [t.strip().lower() for t in text.replace(":", " ").split() if t.strip()]


def _is_qualifier(term: str) -> bool:
    return term in {"in", "stars", "language", "pushed", "topic", "license", "sort", ">", "<"} or term.isdigit()


def build_connector(settings: Settings) -> RepoConnector:
    """Return the GitHub-only backend for the current settings.

    Prefer :func:`reusecode.connectors.composite.build_connector`, which fans
    out across providers; this remains for callers that explicitly want the
    GitHub backend alone.
    """
    if settings.offline:
        return FixtureGitHubConnector()
    return SpritesGitHubConnector(settings)
