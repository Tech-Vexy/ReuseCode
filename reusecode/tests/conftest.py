"""Shared pytest fixtures.

Everything here runs offline against the bundled fixtures, so the suite needs
no network, no GitHub credentials and no Sprite.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from reusecode.agent import ReuseCodeAgent
from reusecode.config import Settings, WorkspacePaths
from reusecode.connectors.github import FixtureGitHubConnector

# The canonical example idea from the plan.
IDEA = (
    "Offline-first school management system for a single school, built with "
    "Python and SQLite. Needs student registration, role-based access control "
    "and academic reporting."
)


@pytest.fixture
def offline_settings() -> Settings:
    return Settings(offline=True)


@pytest.fixture
def workspace(tmp_path: Path) -> WorkspacePaths:
    paths = WorkspacePaths(root=tmp_path / "work")
    paths.ensure()
    return paths


@pytest.fixture
def connector() -> FixtureGitHubConnector:
    return FixtureGitHubConnector()


@pytest.fixture
def store(workspace: WorkspacePaths) -> "MemoryStore":
    from reusecode.memory.store import MemoryStore

    return MemoryStore(workspace)


@pytest.fixture
def agent(offline_settings: Settings, workspace: WorkspacePaths) -> ReuseCodeAgent:
    return ReuseCodeAgent(
        settings=offline_settings,
        paths=workspace,
        connector=FixtureGitHubConnector(),
    )
