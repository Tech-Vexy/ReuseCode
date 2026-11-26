"""Stage 3 - repository metadata retrieval."""

from __future__ import annotations

import asyncio

from ..connectors.github import ConnectorError, GitHubConnector, parse_repo_metadata
from ..schemas import RepoMetadata

__all__ = ["fetch_metadata", "fetch_many"]


async def fetch_metadata(connector: GitHubConnector, full_name: str) -> RepoMetadata:
    """Retrieve and normalise metadata for a single repository."""
    payload = await connector.get_repository(full_name)
    metadata = parse_repo_metadata(payload)

    releases = await connector.list_releases(full_name, per_page=1)
    if releases:
        metadata.latest_release = releases[0].get("tag_name")

    metadata.commit_sha = await connector.get_commit_sha(full_name, metadata.default_branch)
    return metadata


async def fetch_many(
    connector: GitHubConnector, full_names: list[str]
) -> dict[str, RepoMetadata]:
    """Retrieve metadata concurrently, tolerating individual failures."""

    async def one(name: str) -> tuple[str, RepoMetadata | None]:
        try:
            return name, await fetch_metadata(connector, name)
        except ConnectorError:
            return name, None

    results = await asyncio.gather(*(one(name) for name in full_names))
    return {name: meta for name, meta in results if meta is not None}
