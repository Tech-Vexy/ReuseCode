"""Multi-provider repository connector.

Fans discovery out across every configured provider (GitHub, Bitbucket, ...)
and namespaces non-default providers so repository identities cannot collide:
Bitbucket candidates surface as ``bitbucket:workspace/repo`` while GitHub
candidates keep their plain ``owner/repo`` names.

Provider routing for ``provider:name`` lookups:

* ``bitbucket:ws/repo`` -> the Bitbucket connector with ``ws/repo``
* ``github:owner/repo`` or a bare ``owner/repo`` -> the GitHub connector
* a bare name with no GitHub connector configured -> the sole/first provider
"""

from __future__ import annotations

import asyncio
from typing import Any

from ..config import Settings
from .bitbucket import SpritesBitbucketConnector
from .github import (
    ConnectorError,
    ConnectorStatus,
    FixtureGitHubConnector,
    RepoConnector,
    SpritesGitHubConnector,
)

__all__ = ["CompositeConnector", "build_connector"]

# Providers whose names stay unprefixed for backward compatibility.
_DEFAULT_PROVIDERS = {"github"}


class CompositeConnector:
    """Dispatch and fan-out across named :class:`RepoConnector` backends."""

    name = "composite"

    def __init__(self, connectors: dict[str, RepoConnector]) -> None:
        if not connectors:
            raise ValueError("CompositeConnector requires at least one provider")
        self._connectors = dict(connectors)

    # -- naming ---------------------------------------------------------
    def _default_provider(self) -> str:
        if "github" in self._connectors:
            return "github"
        return next(iter(self._connectors))

    def _split(self, full_name: str) -> tuple[str, str]:
        """Return ``(provider, bare_name)`` for a possibly-prefixed name."""
        provider, sep, bare = full_name.partition(":")
        if sep and provider in self._connectors:
            return provider, bare
        return self._default_provider(), full_name

    def _prefix(self, provider: str, full_name: str) -> str:
        if provider in _DEFAULT_PROVIDERS or full_name.startswith(f"{provider}:"):
            return full_name
        return f"{provider}:{full_name}"

    def _reprefix_repo_payload(self, provider: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Ensure a repo payload's ``full_name`` carries the provider prefix."""
        bare = payload.get("full_name")
        if isinstance(bare, str):
            payload["full_name"] = self._prefix(provider, bare)
        return payload

    # -- protocol ---------------------------------------------------------
    async def verify(self) -> ConnectorStatus:
        statuses = await asyncio.gather(*(c.verify() for c in self._connectors.values()))
        by_provider = dict(zip(self._connectors, statuses, strict=True))
        reachable = [s for s in statuses if s.reachable]
        routes: dict[str, bool] = {}
        for s in statuses:
            for route, ok in s.routes.items():
                routes[f"{s.backend}:{route}"] = ok
        detail = "; ".join(
            f"{provider}={'ok' if s.reachable else 'unreachable'}" for provider, s in by_provider.items()
        )
        rate_limit = next((s.rate_limit for s in statuses if s.rate_limit), {})
        return ConnectorStatus(
            backend=self.name,
            reachable=bool(reachable),
            authenticated=any(s.authenticated for s in statuses),
            credential_location="mixed",
            routes=routes,
            rate_limit=rate_limit,
            detail=detail or "no providers",
        )

    async def search_repositories(self, query: str, per_page: int = 8) -> list[dict[str, Any]]:
        async def run(provider: str, connector: RepoConnector) -> list[dict[str, Any]]:
            # Skip providers that cannot possibly authenticate (e.g. Bitbucket
            # with no gateway and no token) instead of erroring per query.
            probe = getattr(connector, "_has_credentials", None)
            if probe is not None and not await probe():
                return []
            items = await connector.search_repositories(query, per_page=per_page)
            for item in items:
                bare = item.get("full_name")
                if isinstance(bare, str):
                    item["full_name"] = self._prefix(provider, bare)
            return items

        results = await asyncio.gather(
            *(run(p, c) for p, c in self._connectors.items()), return_exceptions=True
        )
        merged: list[dict[str, Any]] = []
        errors: list[str] = []
        for (provider, _), outcome in zip(self._connectors.items(), results, strict=True):
            if isinstance(outcome, ConnectorError):
                errors.append(f"{provider}: {outcome}")
            elif isinstance(outcome, Exception):
                errors.append(f"{provider}: {outcome}")
            else:
                merged.extend(outcome)
        if not merged and errors:
            raise ConnectorError("; ".join(errors))
        # De-duplicate on the (possibly prefixed) full_name, keeping order.
        seen: set[str] = set()
        unique: list[dict[str, Any]] = []
        for item in merged:
            key = str(item.get("full_name") or id(item))
            if key in seen:
                continue
            seen.add(key)
            unique.append(item)
        return unique[:per_page]

    async def get_repository(self, full_name: str) -> dict[str, Any]:
        provider, bare = self._split(full_name)
        payload = await self._connectors[provider].get_repository(bare)
        return self._reprefix_repo_payload(provider, payload)

    async def list_tree(self, full_name: str, ref: str, recursive: bool = True) -> list[dict[str, Any]]:
        provider, bare = self._split(full_name)
        return await self._connectors[provider].list_tree(bare, ref, recursive=recursive)

    async def get_file_text(self, full_name: str, path: str, ref: str | None = None) -> str | None:
        provider, bare = self._split(full_name)
        return await self._connectors[provider].get_file_text(bare, path, ref=ref)

    async def list_releases(self, full_name: str, per_page: int = 3) -> list[dict[str, Any]]:
        provider, bare = self._split(full_name)
        return await self._connectors[provider].list_releases(bare, per_page=per_page)

    async def get_commit_sha(self, full_name: str, ref: str) -> str | None:
        provider, bare = self._split(full_name)
        return await self._connectors[provider].get_commit_sha(bare, ref)

    async def aclose(self) -> None:
        for connector in self._connectors.values():
            close = getattr(connector, "aclose", None)
            if close is not None:
                await close()


def build_connector(settings: Settings) -> RepoConnector:
    """Return the appropriate backend(s) for the current settings.

    Offline mode keeps the single GitHub fixture backend. Online runs get a
    :class:`CompositeConnector` fanning out across GitHub and Bitbucket —
    Bitbucket joins only when it has credentials (env config or, inside a
    Sprite, gateway auto-discovery at call time). Bitbucket is listed first so
    internal-code matches win ties in the merged, per-page-limited results.
    """
    if settings.offline:
        return FixtureGitHubConnector()
    connectors: dict[str, RepoConnector] = {"bitbucket": SpritesBitbucketConnector(settings)}
    connectors["github"] = SpritesGitHubConnector(settings)
    return CompositeConnector(connectors)
