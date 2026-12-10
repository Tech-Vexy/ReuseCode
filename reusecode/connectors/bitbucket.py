"""Bitbucket Cloud access for ReuseCode.

``SpritesBitbucketConnector`` implements the same connector protocol as the
GitHub backend but speaks the Bitbucket Cloud 2.0 API, translating every
response into the GitHub-shaped payloads the discovery pipeline already
consumes. Requests can be routed two ways:

* through the Sprites Bitbucket Connector *gateway* (the gateway holds the
  credential and authenticates by Sprite request signature), or
* directly to ``api.bitbucket.org`` with ``REUSECODE_BITBUCKET_TOKEN``.

Bitbucket differences handled here:

* No global public-repository search. ``search_repositories`` is scoped to the
  workspaces in ``REUSECODE_BITBUCKET_WORKSPACES`` (internal-code-first
  discovery); without workspaces it queries the repositories visible to the
  token. Public Bitbucket discovery is expected to come from web search.
* No SPDX licence field and no star count. ``get_repository`` reads the
  LICENSE file and detects the SPDX identifier, and uses the watchers/forks
  counts as the popularity signal (mapped onto the GitHub-shaped
  ``stargazers_count``/``forks_count`` fields).
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

import httpx

from ..config import Settings
from .gateway import discover_bitbucket_gateway
from .github import ConnectorError, ConnectorStatus, _HttpConnector

__all__ = [
    "SpritesBitbucketConnector",
    "FixtureBitbucketConnector",
    "discover_bitbucket_gateway",
    "detect_spdx",
]

# A Bitbucket repo is addressed as "workspace/repo_slug" - the same two-segment
# shape GitHub uses, so ``full_name`` flows through the pipeline unchanged.
_REPO_PATH_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")

# Extracts "workspace/repo" from bitbucket.org URLs found by web search.
_BITBUCKET_REPO_URL_RE = re.compile(r"bitbucket\.org/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)")

# Bound on tree entries collected during a recursive src walk, mirroring the
# inspection stage's own file-count limits.
_MAX_TREE_ENTRIES = 5000

# SPDX detection from raw LICENSE text. Order matters: copyleft licences are
# checked before permissive ones so e.g. an AGPL header is not mistaken for
# GPL-only text.
_SPDX_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("AGPL-3.0", re.compile(r"GNU AFFERO GENERAL PUBLIC LICENSE", re.IGNORECASE)),
    ("GPL-3.0", re.compile(r"GNU GENERAL PUBLIC LICENSE.*(?:Version 3|v3)", re.IGNORECASE | re.DOTALL)),
    ("GPL-2.0", re.compile(r"GNU GENERAL PUBLIC LICENSE.*(?:Version 2|v2)", re.IGNORECASE | re.DOTALL)),
    ("LGPL-3.0", re.compile(r"LESSER GENERAL PUBLIC LICENSE.*(?:Version 3|v3)", re.IGNORECASE | re.DOTALL)),
    ("LGPL-2.1", re.compile(r"LESSER GENERAL PUBLIC LICENSE.*(?:Version 2\.1|v2\.1)", re.IGNORECASE | re.DOTALL)),
    ("MPL-2.0", re.compile(r"Mozilla Public License.*2\.0", re.IGNORECASE | re.DOTALL)),
    ("Apache-2.0", re.compile(r"Apache License.*?Version 2\.0", re.IGNORECASE | re.DOTALL)),
    ("BSD-3-Clause", re.compile(r"Redistribution and use.*?Neither the name", re.IGNORECASE | re.DOTALL)),
    ("BSD-2-Clause", re.compile(r"Redistribution and use", re.IGNORECASE)),
    ("MIT", re.compile(r"Permission is hereby granted, free of charge", re.IGNORECASE)),
    ("ISC", re.compile(r"Permission to use, copy, modify, and/or distribute", re.IGNORECASE)),
    ("Unlicense", re.compile(r"The Unlicense", re.IGNORECASE)),
    ("CC0-1.0", re.compile(r"CC0 1\.0|Creative Commons Zero", re.IGNORECASE)),
)

_LICENSE_CANDIDATES = ("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING", "LICENSE-MIT")


def detect_spdx(text: str) -> str | None:
    """Best-effort SPDX identifier detection from LICENSE file text."""
    for spdx_id, pattern in _SPDX_PATTERNS:
        if pattern.search(text or ""):
            return spdx_id
    return None


def _quote_path(path: str) -> str:
    return "/".join(quote(segment, safe="") for segment in path.split("/"))


def _bbql_query(query: str) -> str:
    """Translate a GitHub-style free-text query into Bitbucket's BBQL ``q``.

    GitHub qualifiers the query generator emits (``language:Python``,
    ``in:name,description``) are stripped or translated; remaining terms become
    a ``name ~``/``description ~`` clause.
    """
    language = None
    terms: list[str] = []
    for token in query.split():
        lowered = token.lower()
        if lowered.startswith("language:"):
            language = token.split(":", 1)[1].strip("'\"")
            continue
        if ":" in token or token in {"in", "name,description"}:
            # Other GitHub qualifiers (stars:, topic:, in:name,description...).
            continue
        terms.append(token.strip("'\""))
    phrase = " ".join(terms).strip()
    if not phrase:
        phrase = query.strip().strip("'\"")
    escaped = phrase.replace('"', "'")
    clause = f'(name ~ "{escaped}" OR description ~ "{escaped}")'
    if language:
        lang = language.replace('"', "'")
        clause += f' AND language = "{lang}"'
    return clause


def _repo_to_github(payload: dict[str, Any], *, full_name: str | None = None) -> dict[str, Any]:
    """Normalise a Bitbucket repository object into the GitHub payload shape."""
    links = payload.get("links") or {}
    html = links.get("html") or {}
    mainbranch = payload.get("mainbranch") or {}
    name = full_name or payload.get("full_name") or f"{payload.get('workspace', {}).get('slug', '?')}/{payload.get('slug', '?')}"
    size_bytes = int(payload.get("size") or 0)
    return {
        "full_name": name,
        "html_url": html.get("href") or f"https://bitbucket.org/{name}",
        "description": payload.get("description"),
        "language": payload.get("language"),
        # Bitbucket has no star count; watchers/forks are the closest signals
        # and are filled in by get_repository. Search results carry 0.
        "stargazers_count": 0,
        "forks_count": 0,
        "open_issues_count": 0,
        "license": None,
        "default_branch": mainbranch.get("name") or payload.get("mainbranch", {}).get("name") or "main",
        # Bitbucket reports repository size in bytes; GitHub reports KB.
        "size": max(1, size_bytes // 1024),
        "pushed_at": payload.get("updated_on"),
        "created_at": payload.get("created_on"),
        "archived": False,
        "is_private": bool(payload.get("is_private")),
        "topics": [],
    }


def _tree_entry_to_github(entry: dict[str, Any], prefix: str) -> dict[str, Any] | None:
    """Map one Bitbucket src-listing entry to a GitHub tree item."""
    raw_path = entry.get("path")
    if not raw_path:
        return None
    # Listing paths are relative to the directory that was listed; join with
    # the prefix unless the API already returned a repo-root-relative path.
    if prefix and not raw_path.startswith(prefix + "/") and raw_path != prefix:
        path = f"{prefix}/{raw_path}" if prefix else raw_path
    else:
        path = raw_path
    kind = entry.get("type")
    if kind == "commit_directory":
        gtype = "tree"
    elif kind == "commit_file":
        gtype = "blob"
    else:
        gtype = "tree" if entry.get("type") in {None, "tree"} else "blob"
    return {"path": path, "type": gtype, "size": entry.get("size")}


class SpritesBitbucketConnector(_HttpConnector):
    """Bitbucket Cloud backend speaking the connector protocol.

    The API base resolves in order:

    1. ``REUSECODE_BITBUCKET_GATEWAY_URL`` (explicit override).
    2. Auto-discovery via ``GET /v1/gateway/list`` inside a Sprite.
    3. ``REUSECODE_BITBUCKET_API_BASE`` direct calls, authenticated with
       ``REUSECODE_BITBUCKET_TOKEN``.
    """

    name = "sprites-bitbucket"

    def __init__(self, settings: Settings, *, client: httpx.AsyncClient | None = None) -> None:
        super().__init__(settings, client=client)
        self._gateway_cache: str | None = None
        self._gateway_resolved = False

    async def _aclient(self) -> httpx.AsyncClient:
        # The shared base class defaults to GitHub's vendored Accept header;
        # Bitbucket wants plain JSON.
        if self._client is None:
            headers = {"Accept": "application/json", "User-Agent": self._settings.git_user_agent}
            self._client = httpx.AsyncClient(
                headers=headers, timeout=self._settings.request_timeout, follow_redirects=True
            )
        return self._client

    def _auth_headers(self) -> dict[str, str]:
        token = self._settings.bitbucket_token
        return {"Authorization": f"Bearer {token}"} if token else {}

    def _workspaces(self) -> list[str]:
        return [w.strip() for w in self._settings.bitbucket_workspaces.split(",") if w.strip()]

    async def _discover_gateway(self) -> str | None:
        if not self._gateway_resolved:
            self._gateway_resolved = True
            self._gateway_cache = await discover_bitbucket_gateway(await self._aclient())
        return self._gateway_cache

    async def _has_credentials(self) -> bool:
        """True when a gateway URL, token, or discoverable gateway exists."""
        if self._settings.bitbucket_gateway_url or self._settings.bitbucket_token:
            return True
        return await self._discover_gateway() is not None

    async def _base(self) -> str:
        env_base = self._settings.bitbucket_gateway_url
        if env_base:
            return env_base.rstrip("/")
        discovered = await self._discover_gateway()
        if discovered:
            return discovered
        if self._settings.bitbucket_token:
            return self._settings.bitbucket_api_base.rstrip("/")
        raise ConnectorError(
            "No Bitbucket connector gateway found. Either run ReuseCode inside a "
            "Sprite with the Bitbucket connector granted (auto-discovery via "
            "/v1/gateway/list), set REUSECODE_BITBUCKET_GATEWAY_URL to the "
            "connector's gateway URL, set REUSECODE_BITBUCKET_TOKEN for local "
            "development, or leave Bitbucket disabled."
        )

    async def verify(self) -> ConnectorStatus:
        status = ConnectorStatus(
            backend=self.name,
            credential_location="gateway" if self._settings.bitbucket_gateway_url else "direct token",
            authenticated=bool(self._settings.bitbucket_token),
        )
        try:
            await self.get_repository("atlassian/python-bitbucket")
            status.reachable = True
            # Gateway calls authenticate via the Sprite's request signature,
            # not a token, so reachability implies authentication here.
            status.authenticated = True
            status.routes["repos"] = True
        except ConnectorError as exc:
            return status.model_copy(update={"detail": str(exc), "rate_limit": self._rate_limit_snapshot()})

        probes = {
            "search": lambda: self.search_repositories("bitbucket", per_page=1),
            "trees": lambda: self.list_tree("atlassian/python-bitbucket", "master", recursive=False),
            "contents": lambda: self.get_file_text("atlassian/python-bitbucket", "README.rst"),
            "releases": lambda: self.list_releases("atlassian/python-bitbucket", per_page=1),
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

    async def search_repositories(self, query: str, per_page: int = 8) -> list[dict[str, Any]]:
        base = await self._base()
        bbql = _bbql_query(query)
        params = {"q": bbql, "pagelen": min(per_page, 100), "sort": "-updated_on"}
        workspaces = self._workspaces()
        if not workspaces:
            # Bitbucket has no public global-repo search; discover public
            # candidates through web search (Tavily/Brave/Sprites gateway)
            # and hydrate each hit through the normal repo endpoint.
            hits = await self._public_search_via_web(query, per_page)
            if hits:
                return hits
            urls = [f"{base}/repositories"]
        else:
            urls = [f"{base}/repositories/{quote(ws, safe='')}" for ws in workspaces]

        items: list[dict[str, Any]] = []
        failures = 0
        for url in urls:
            try:
                resp = await self._get(url, params=params)
            except ConnectorError:
                # One workspace being inaccessible should not sink the others.
                failures += 1
                continue
            for repo in resp.json().get("values") or []:
                items.append(_repo_to_github(repo))
        if failures == len(urls):
            raise ConnectorError(f"all Bitbucket workspace queries failed for: {query!r}")
        return items[:per_page]

    async def _public_search_via_web(self, query: str, per_page: int) -> list[dict[str, Any]]:
        """Find public Bitbucket repos via web search, then hydrate them.

        Returns ``[]`` when web search is unavailable or yields no repo links;
        the caller then falls back to the (token-scoped) repositories endpoint.
        """
        try:
            from ..code_agent import _web_search_impl

            results = await _web_search_impl(
                f"{query} site:bitbucket.org", provider="auto", max_results=min(per_page * 2, 10)
            )
        except Exception:
            return []

        repos: list[dict[str, Any]] = []
        seen: set[str] = set()
        for result in results:
            match = _BITBUCKET_REPO_URL_RE.search(result.url)
            if not match:
                continue
            full_name = match.group(1)
            if full_name in seen:
                continue
            seen.add(full_name)
            try:
                repos.append(await self.get_repository(full_name))
            except ConnectorError:
                continue
            if len(repos) >= per_page:
                break
        return repos

    async def get_repository(self, full_name: str) -> dict[str, Any]:
        if not _REPO_PATH_RE.match(full_name):
            raise ConnectorError(f"invalid Bitbucket repository name: {full_name!r}")
        resp = await self._get(f"{await self._base()}/repositories/{full_name}")
        payload = _repo_to_github(resp.json())

        # Bitbucket exposes no star count; watchers and forks are the closest
        # popularity signals, so they fill the GitHub-shaped fields the
        # scoring stage already understands.
        watchers = await self._collection_size(full_name, "watchers")
        forks = await self._collection_size(full_name, "forks")
        payload["stargazers_count"] = watchers
        payload["forks_count"] = forks

        # No SPDX licence field exists; read the LICENSE file instead.
        branch = payload.get("default_branch") or "main"
        for candidate in _LICENSE_CANDIDATES:
            try:
                text = await self.get_file_text(full_name, candidate, branch)
            except ConnectorError:
                text = None
            spdx = detect_spdx(text) if text else None
            if spdx:
                payload["license"] = {"spdx_id": spdx}
                break
        return payload

    async def _collection_size(self, full_name: str, collection: str) -> int:
        """Total size of a repo sub-collection (watchers/forks) via pagelen=1."""
        try:
            resp = await self._get(
                f"{await self._base()}/repositories/{full_name}/{collection}", params={"pagelen": 1}
            )
        except ConnectorError:
            return 0
        size = resp.json().get("size")
        return int(size) if isinstance(size, int) else 0

    async def list_tree(self, full_name: str, ref: str, recursive: bool = True) -> list[dict[str, Any]]:
        if not _REPO_PATH_RE.match(full_name):
            raise ConnectorError(f"invalid Bitbucket repository name: {full_name!r}")
        base = await self._base()
        entries: list[dict[str, Any]] = []

        # Breadth-first walk of the src endpoint. Each directory listing is
        # paginated; ``next`` is an absolute URL we can follow directly.
        queue: list[tuple[str, str]] = [("", f"{base}/repositories/{full_name}/src/{quote(ref, safe='')}/")]
        while queue and len(entries) < _MAX_TREE_ENTRIES:
            prefix, url = queue.pop(0)
            while url and len(entries) < _MAX_TREE_ENTRIES:
                resp = await self._get(url, params={"pagelen": 100})
                payload = resp.json()
                for item in payload.get("values") or []:
                    mapped = _tree_entry_to_github(item, prefix)
                    if mapped is None:
                        continue
                    entries.append(mapped)
                    if recursive and mapped["type"] == "tree":
                        sub = f"{base}/repositories/{full_name}/src/{quote(ref, safe='')}/{_quote_path(mapped['path'])}"
                        queue.append((mapped["path"], sub))
                url = payload.get("next") or ""
        return entries

    async def get_file_text(self, full_name: str, path: str, ref: str | None = None) -> str | None:
        if not _REPO_PATH_RE.match(full_name):
            return None
        ref = ref or "HEAD"
        url = f"{await self._base()}/repositories/{full_name}/src/{quote(ref, safe='')}/{_quote_path(path)}"
        try:
            resp = await self._get(url)
        except ConnectorError:
            return None
        # A directory listing comes back as a paginated JSON document; file
        # contents come back raw. Treat JSON-with-values as "not a file".
        content_type = resp.headers.get("Content-Type", "")
        text = resp.text
        if "application/json" in content_type and '"values"' in text[:200]:
            return None
        return text

    async def list_releases(self, full_name: str, per_page: int = 3) -> list[dict[str, Any]]:
        try:
            resp = await self._get(
                f"{await self._base()}/repositories/{full_name}/tags", params={"pagelen": min(per_page, 100)}
            )
        except ConnectorError:
            return []
        releases: list[dict[str, Any]] = []
        for tag in resp.json().get("values") or []:
            target = tag.get("target") or {}
            releases.append(
                {
                    "tag_name": tag.get("name"),
                    "name": tag.get("name"),
                    "published_at": target.get("date"),
                    "target": {"sha": target.get("hash")},
                }
            )
        return releases[:per_page]

    async def get_commit_sha(self, full_name: str, ref: str) -> str | None:
        try:
            resp = await self._get(
                f"{await self._base()}/repositories/{full_name}/commits/{quote(ref, safe='')}",
                params={"pagelen": 1},
            )
        except ConnectorError:
            return None
        values = resp.json().get("values") or []
        return values[0].get("hash") if values else None


class FixtureBitbucketConnector:
    """Deterministic offline Bitbucket backend used by tests and demos.

    Same contract as :class:`FixtureGitHubConnector` - it returns
    GitHub-shaped payloads backed by the bundled Bitbucket fixture set.
    """

    name = "fixtures-bitbucket"

    def __init__(self, fixtures: dict[str, Any] | None = None) -> None:
        if fixtures is None:
            from ..fixtures.offline_bitbucket import FIXTURES

            fixtures = FIXTURES
        from .github import FixtureGitHubConnector

        self._inner = FixtureGitHubConnector(fixtures=fixtures)

    async def verify(self) -> ConnectorStatus:
        status = await self._inner.verify()
        return status.model_copy(update={"backend": self.name, "detail": "offline bitbucket fixture backend"})

    async def search_repositories(self, query: str, per_page: int = 8) -> list[dict[str, Any]]:
        return await self._inner.search_repositories(query, per_page=per_page)

    async def get_repository(self, full_name: str) -> dict[str, Any]:
        return await self._inner.get_repository(full_name)

    async def list_tree(self, full_name: str, ref: str, recursive: bool = True) -> list[dict[str, Any]]:
        return await self._inner.list_tree(full_name, ref, recursive=recursive)

    async def get_file_text(self, full_name: str, path: str, ref: str | None = None) -> str | None:
        return await self._inner.get_file_text(full_name, path, ref=ref)

    async def list_releases(self, full_name: str, per_page: int = 3) -> list[dict[str, Any]]:
        return await self._inner.list_releases(full_name, per_page=per_page)

    async def get_commit_sha(self, full_name: str, ref: str) -> str | None:
        return await self._inner.get_commit_sha(full_name, ref)

    async def aclose(self) -> None:
        return None
