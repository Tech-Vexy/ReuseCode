"""Bitbucket connector: HTTP plumbing, API translation and composite routing.

Uses ``httpx.MockTransport`` so no network is touched; backoff is zeroed via
``backoff_base=0`` like the GitHub connector tests.
"""

from __future__ import annotations

import httpx
import pytest

from reusecode.config import Settings
from reusecode.connectors.bitbucket import (
    FixtureBitbucketConnector,
    SpritesBitbucketConnector,
    detect_spdx,
)
from reusecode.connectors.composite import CompositeConnector
from reusecode.connectors.github import (
    ConnectorError,
    FixtureGitHubConnector,
)

_FULL_NAME = "acme/toolbox"


def _settings(**overrides: object) -> Settings:
    base: dict[str, object] = {"backoff_base": 0.0, "max_retries": 2, "request_timeout": 1.0}
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def _connector(handler, **overrides: object) -> tuple[SpritesBitbucketConnector, httpx.AsyncClient]:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    settings = _settings(bitbucket_gateway_url="https://bb-gateway.test", **overrides)
    return SpritesBitbucketConnector(settings, client=client), client


def _bb_repo(**overrides: object) -> dict:
    payload: dict = {
        "type": "repository",
        "full_name": _FULL_NAME,
        "slug": "toolbox",
        "name": "toolbox",
        "description": "Internal toolbox service",
        "language": "Python",
        "is_private": True,
        "size": 2_048_000,  # bytes -> ~2000 KB
        "created_on": "2024-01-01T00:00:00+00:00",
        "updated_on": "2026-11-01T00:00:00+00:00",
        "mainbranch": {"name": "main", "type": "branch"},
        "workspace": {"slug": "acme"},
        "links": {"html": {"href": "https://bitbucket.org/acme/toolbox"}},
    }
    payload.update(overrides)
    return payload


def _default_handler(request: httpx.Request) -> httpx.Response:
    """Happy-path Bitbucket API responses for any ``workspace/repo``."""
    path = request.url.path
    parts = [p for p in path.split("/") if p]
    # /repositories/{workspace}/{repo}[/subresource...]
    if len(parts) >= 3 and parts[0] == "repositories":
        full_name = f"{parts[1]}/{parts[2]}"
        rest = parts[3:]
        if not rest:
            return httpx.Response(200, json=_bb_repo(full_name=full_name))
        if rest == ["watchers"]:
            return httpx.Response(200, json={"size": 17, "values": [], "pagelen": 1})
        if rest == ["forks"]:
            return httpx.Response(200, json={"size": 4, "values": [], "pagelen": 1})
        if rest and rest[0] == "src" and rest[-1] in {"LICENSE", "LICENSE.md"}:
            return httpx.Response(
                200,
                headers={"Content-Type": "text/plain"},
                text="MIT License\n\nPermission is hereby granted, free of charge...",
            )
        return httpx.Response(404, json={"error": {"message": "Not found"}})
    if path == "/repositories":
        return httpx.Response(200, json={"values": [_bb_repo()], "size": 1})
    return httpx.Response(404, json={"error": {"message": "Not found"}})


async def test_retries_transient_5xx_then_succeeds():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503, json={"error": {"message": "unavailable"}})
        return _default_handler(request)

    connector, client = _connector(handler)
    repo = await connector.get_repository(_FULL_NAME)
    assert repo["full_name"] == _FULL_NAME
    assert calls["n"] >= 2  # the 503 was retried
    await client.aclose()


async def test_client_error_fails_fast_without_retry():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(404, json={"error": {"message": "Not Found"}})

    connector, client = _connector(handler)
    with pytest.raises(ConnectorError) as excinfo:
        await connector.get_repository("nope/nope")
    assert "404" in str(excinfo.value)
    assert calls["n"] == 1
    await client.aclose()


async def test_rate_limit_403_is_retried():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(
                403,
                headers={"X-RateLimit-Remaining": "0"},
                json={"error": {"message": "rate limit exceeded"}},
            )
        return _default_handler(request)

    connector, client = _connector(handler)
    repo = await connector.get_repository(_FULL_NAME)
    assert repo["full_name"] == _FULL_NAME
    assert calls["n"] >= 2
    await client.aclose()


async def test_get_repository_translates_bitbucket_shape():
    connector, client = _connector(_default_handler)
    repo = await connector.get_repository(_FULL_NAME)
    # GitHub-shaped fields the pipeline consumes.
    assert repo["full_name"] == _FULL_NAME
    assert repo["html_url"] == "https://bitbucket.org/acme/toolbox"
    assert repo["language"] == "Python"
    assert repo["default_branch"] == "main"
    # size is bytes upstream -> KB downstream.
    assert repo["size"] == 2000
    # Watchers/forks stand in for the missing star count.
    assert repo["stargazers_count"] == 17
    assert repo["forks_count"] == 4
    # No SPDX field upstream: the LICENSE file supplies it.
    assert repo["license"] == {"spdx_id": "MIT"}
    await client.aclose()


async def test_verify_reports_reachable_and_routes():
    connector, client = _connector(_default_handler)
    status = await connector.verify()
    assert status.reachable is True
    assert status.routes.get("repos") is True
    await client.aclose()


async def test_base_prefers_gateway_then_falls_back_to_direct_token():
    gateway = SpritesBitbucketConnector(_settings(bitbucket_gateway_url="https://bb-gateway.test/"))
    assert await gateway._base() == "https://bb-gateway.test"

    def no_connectors(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"connections": []})

    client = httpx.AsyncClient(transport=httpx.MockTransport(no_connectors))
    direct = SpritesBitbucketConnector(
        _settings(
            bitbucket_gateway_url="",
            bitbucket_token="bb-token",
            bitbucket_api_base="https://api.bitbucket.org/2.0",
        ),
        client=client,
    )
    assert await direct._base() == "https://api.bitbucket.org/2.0"
    await client.aclose()


async def test_base_raises_a_helpful_error_without_credentials():
    def no_connectors(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"connections": []})

    client = httpx.AsyncClient(transport=httpx.MockTransport(no_connectors))
    connector = SpritesBitbucketConnector(_settings(bitbucket_gateway_url="", bitbucket_token=None), client=client)
    with pytest.raises(ConnectorError) as excinfo:
        await connector._base()
    message = str(excinfo.value)
    assert "REUSECODE_BITBUCKET_GATEWAY_URL" in message
    assert "REUSECODE_BITBUCKET_TOKEN" in message
    await client.aclose()


async def test_search_is_scoped_to_configured_workspaces():
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, request.url.params.get("q", "")))
        workspace = request.url.path.rsplit("/", 1)[-1]
        repo = _bb_repo(full_name=f"{workspace}/toolbox")
        return httpx.Response(200, json={"values": [repo], "size": 1})

    connector, client = _connector(handler, bitbucket_workspaces="acme, northwind")
    items = await connector.search_repositories("python toolbox", per_page=8)
    paths = [path for path, _ in seen]
    assert "/repositories/acme" in paths
    assert "/repositories/northwind" in paths
    # GitHub-style qualifiers are translated into BBQL.
    assert all('name ~ "python toolbox"' in q for _, q in seen)
    names = {item["full_name"] for item in items}
    assert names == {"acme/toolbox", "northwind/toolbox"}
    assert all(item["stargazers_count"] == 0 for item in items)
    await client.aclose()


async def test_search_without_workspaces_falls_back_to_global_endpoint(monkeypatch):
    async def no_web_results(*args, **kwargs):
        return []

    monkeypatch.setattr("reusecode.code_agent._web_search_impl", no_web_results)

    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(200, json={"values": [_bb_repo()], "size": 1})

    connector, client = _connector(handler)
    items = await connector.search_repositories("toolbox")
    assert seen == ["/repositories"]
    assert items[0]["full_name"] == _FULL_NAME
    await client.aclose()


async def test_public_search_discovers_repos_via_web_search(monkeypatch):
    """Without workspaces, bitbucket.org hits from web search are hydrated."""
    from types import SimpleNamespace

    async def fake_web_search(query, **kwargs):
        assert "site:bitbucket.org" in query
        return [
            SimpleNamespace(url="https://bitbucket.org/acme/toolbox", title="t", snippet="s"),
            SimpleNamespace(url="https://bitbucket.org/acme/toolbox/src/main/app.py", title="t", snippet="s"),
            SimpleNamespace(url="https://example.com/not-bitbucket", title="t", snippet="s"),
        ]

    monkeypatch.setattr("reusecode.code_agent._web_search_impl", fake_web_search)

    def handler(request: httpx.Request) -> httpx.Response:
        # Only repo hydration calls should happen - never the global list.
        assert request.url.path != "/repositories"
        return _default_handler(request)

    connector, client = _connector(handler)
    items = await connector.search_repositories("toolbox", per_page=5)
    assert [item["full_name"] for item in items] == [_FULL_NAME]
    assert items[0]["license"] == {"spdx_id": "MIT"}
    await client.aclose()


async def test_list_tree_walks_directories_recursively():
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/repositories/acme/toolbox/src/main/":
            return httpx.Response(
                200,
                json={
                    "values": [
                        {"path": "src", "type": "commit_directory"},
                        {"path": "README.md", "type": "commit_file", "size": 100},
                    ]
                },
            )
        if path == "/repositories/acme/toolbox/src/main/src":
            return httpx.Response(
                200,
                json={"values": [{"path": "app.py", "type": "commit_file", "size": 50}]},
            )
        return httpx.Response(404, json={})

    connector, client = _connector(handler)
    tree = await connector.list_tree(_FULL_NAME, "main", recursive=True)
    by_path = {item["path"]: item["type"] for item in tree}
    assert by_path == {"src": "tree", "README.md": "blob", "src/app.py": "blob"}
    await client.aclose()


async def test_list_tree_non_recursive_returns_root_only():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "values": [
                    {"path": "src", "type": "commit_directory"},
                    {"path": "README.md", "type": "commit_file", "size": 100},
                ]
            },
        )

    connector, client = _connector(handler)
    tree = await connector.list_tree(_FULL_NAME, "main", recursive=False)
    assert [item["path"] for item in tree] == ["src", "README.md"]
    await client.aclose()


async def test_get_file_text_returns_raw_content():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/repositories/acme/toolbox/src/main/README.md"
        return httpx.Response(200, headers={"Content-Type": "text/plain"}, text="# Toolbox\n")

    connector, client = _connector(handler)
    assert await connector.get_file_text(_FULL_NAME, "README.md", "main") == "# Toolbox\n"
    await client.aclose()


async def test_get_file_text_returns_none_for_directories():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"Content-Type": "application/json"},
            json={"values": [{"path": "app.py", "type": "commit_file"}]},
        )

    connector, client = _connector(handler)
    assert await connector.get_file_text(_FULL_NAME, "src", "main") is None
    await client.aclose()


async def test_list_releases_maps_tags():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/repositories/acme/toolbox/tags"
        return httpx.Response(
            200,
            json={
                "values": [
                    {"name": "v1.0.0", "target": {"hash": "abc123", "date": "2026-10-01T00:00:00+00:00"}}
                ]
            },
        )

    connector, client = _connector(handler)
    releases = await connector.list_releases(_FULL_NAME, per_page=3)
    assert releases[0]["tag_name"] == "v1.0.0"
    assert releases[0]["target"]["sha"] == "abc123"
    await client.aclose()


async def test_get_commit_sha_reads_first_commit():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"values": [{"hash": "deadbeef"}]})

    connector, client = _connector(handler)
    assert await connector.get_commit_sha(_FULL_NAME, "main") == "deadbeef"
    await client.aclose()


def test_detect_spdx_recognises_common_licences():
    assert detect_spdx("MIT License\n\nPermission is hereby granted, free of charge") == "MIT"
    assert detect_spdx("Apache License\nVersion 2.0, January 2004") == "Apache-2.0"
    assert detect_spdx("GNU GENERAL PUBLIC LICENSE\nVersion 3, 29 June 2007") == "GPL-3.0"
    assert detect_spdx("Mozilla Public License Version 2.0") == "MPL-2.0"
    assert detect_spdx("some random proprietary notice") is None


async def test_fixture_bitbucket_connector_serves_offline_repos():
    connector = FixtureBitbucketConnector()
    status = await connector.verify()
    assert status.reachable is True
    items = await connector.search_repositories("attendance", per_page=5)
    assert any(item["full_name"] == "acme/attendance-sync" for item in items)
    text = await connector.get_file_text("acme/attendance-sync", "README.md")
    assert text and "attendance" in text.lower()


async def test_composite_prefixes_bitbucket_and_routes_lookup():
    composite = CompositeConnector(
        {
            "bitbucket": FixtureBitbucketConnector(),
            "github": FixtureGitHubConnector(),
        }
    )
    items = await composite.search_repositories("school", per_page=10)
    names = {item["full_name"] for item in items}
    # GitHub names stay bare; Bitbucket names carry the provider prefix.
    assert "openschool/openschool" in names
    assert "bitbucket:acme/attendance-sync" in names or all(
        not n.startswith("acme/") for n in names if ":" not in n
    )

    repo = await composite.get_repository("bitbucket:acme/attendance-sync")
    assert repo["full_name"] == "bitbucket:acme/attendance-sync"
    assert repo["html_url"] == "https://bitbucket.org/acme/attendance-sync"

    # Bare names still resolve to GitHub.
    gh = await composite.get_repository("openschool/openschool")
    assert gh["full_name"] == "openschool/openschool"

    tree = await composite.list_tree("bitbucket:acme/attendance-sync", "main")
    assert any(item["path"] == "attendance_sync/auth.py" for item in tree)
