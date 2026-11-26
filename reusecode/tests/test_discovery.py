"""Stage 2/3 - discovery fan-out, deduplication and shortlisting."""

from __future__ import annotations

from reusecode.connectors.github import ConnectorStatus, FixtureGitHubConnector
from reusecode.discovery.metadata import fetch_metadata
from reusecode.discovery.search import decompose_idea, discover

from .conftest import IDEA


async def test_connector_verify_reports_routes():
    status = await FixtureGitHubConnector().verify()
    assert isinstance(status, ConnectorStatus)
    assert status.reachable
    assert status.supports("search")
    assert status.supports("trees")


async def test_search_matches_by_keyword(connector):
    hits = await connector.search_repositories("school management", per_page=10)
    names = {r["full_name"] for r in hits}
    assert "schoolflow/schoolflow" in names
    assert "awesome/awesome-school-management" in names


async def test_discover_deduplicates_and_shortlists(connector, offline_settings):
    spec = decompose_idea(IDEA)
    result = await discover(connector, spec, offline_settings)

    assert result.connector_verified is True
    assert result.raw_candidates >= 5
    assert result.deduplicated >= 4
    # shortlist is never larger than the configured size
    assert 0 < len(result.shortlist) <= offline_settings.shortlist_size
    # candidates are ranked by their discovery score, descending
    scores = [c.score_hint for c in result.candidates]
    assert scores == sorted(scores, reverse=True)
    # deep inspection is a subset of the shortlist
    assert set(result.deep_inspection).issubset(set(result.shortlist))


async def test_metadata_normalises_license_and_commit(connector):
    metadata = await fetch_metadata(connector, "openschool/openschool")
    assert metadata.license_spdx == "MIT"
    assert metadata.stars > 0
    assert metadata.commit_sha
    assert metadata.primary_language == "Python"
