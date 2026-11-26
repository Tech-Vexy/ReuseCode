"""Stage 4 - two-pass repository inspection and safety guards."""

from __future__ import annotations

from pathlib import Path

from reusecode.discovery.inspection import (
    is_safe_relpath,
    shallow_inspect,
    shallow_inspect_local,
    targeted_inspect,
)
from reusecode.discovery.metadata import fetch_metadata
from reusecode.discovery.search import decompose_idea
from reusecode.execution.cloning import materialize_fixture

from .conftest import IDEA


def test_is_safe_relpath_rejects_escapes():
    assert is_safe_relpath("apps/students/models.py")
    assert not is_safe_relpath("../secrets.txt")
    assert not is_safe_relpath("/etc/passwd")
    assert not is_safe_relpath("a/../../b")


async def test_shallow_inspection_collects_structure(connector, offline_settings):
    metadata = await fetch_metadata(connector, "openschool/openschool")
    inspection = await shallow_inspect(connector, metadata.full_name, metadata, offline_settings)

    assert inspection.readme_excerpt
    assert "manage.py" in inspection.entrypoints
    manifests = {m.path: m for m in inspection.manifests}
    assert "requirements.txt" in manifests
    assert "Django" in manifests["requirements.txt"].dependencies
    assert any(p.startswith("docs/") for p in inspection.docs_files)
    assert "apps/students/tests.py" in inspection.test_files


async def test_targeted_inspection_reads_relevant_source(connector, offline_settings):
    spec = decompose_idea(IDEA)
    metadata = await fetch_metadata(connector, "schoolflow/schoolflow")
    shallow = await shallow_inspect(connector, metadata.full_name, metadata, offline_settings)
    deep = await targeted_inspect(connector, shallow, spec, offline_settings)

    assert deep.source_snippets
    # the RBAC module and at least one test file are read for a deep candidate
    assert "schoolflow/auth.py" in deep.source_snippets
    assert any(p.startswith("tests/") for p in deep.source_snippets)


async def test_local_inspection_after_materialised_clone(tmp_path, connector, offline_settings):
    metadata = await fetch_metadata(connector, "schoolflow/schoolflow")
    dest = tmp_path / "checkout"
    result = materialize_fixture("schoolflow/schoolflow", dest)
    assert result.success

    inspection = shallow_inspect_local(dest, metadata, offline_settings)
    paths = inspection.file_paths()
    assert "schoolflow/auth.py" in paths
    assert inspection.readme_excerpt
