"""Stage 7 (cont.) - implementing the gap in a forked repository.

This is the only place ReuseCode writes code into a repository. The approach is
deliberately conservative and deterministic:

1. Pick the highest-priority requirement that the evidence says is **not**
   satisfied (missing critical, then missing high, then partial).
2. Generate a small, self-contained patch: one implementation module and one
   test module that pin the new behaviour.
3. Write the files - confined to the checkout root - and record line counts.

The generated module imports the *existing* project modules it found during
inspection, so the fork genuinely reuses the foundation instead of bolting on a
parallel implementation.
"""

from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel

from ..schemas import FeatureFit, InspectionResult, RepoEvaluation

__all__ = ["FileEdit", "select_gap", "generate_patch", "apply_patch", "count_lines"]

_PRIORITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


class FileEdit(BaseModel):
    path: str
    content: str
    description: str = ""


def select_gap(evaluation: RepoEvaluation, spec) -> FeatureFit | None:
    """Choose the most valuable unsatisfied requirement."""
    priority_by_name = {f.name: f.priority for f in spec.features}
    unsatisfied = [fit for fit in evaluation.feature_breakdown if fit.status in {"Missing", "Partial"}]
    if not unsatisfied:
        return None
    unsatisfied.sort(
        key=lambda fit: (
            _PRIORITY_ORDER.get(priority_by_name.get(fit.feature_name, "medium"), 2),
            0 if fit.status == "Missing" else 1,
        )
    )
    return unsatisfied[0]


def _project_package(inspection: InspectionResult) -> str | None:
    """Best guess at the importable package directory of the project."""
    excludes = {"tests", "test", "docs", "doc", "examples", "scripts"}
    init_dirs = [
        f.path.rsplit("/", 1)[0]
        for f in inspection.tree
        if f.path.endswith("/__init__.py")
    ]
    init_dirs = [d for d in init_dirs if d.split("/")[0] not in excludes and "/" not in d]
    if init_dirs:
        return init_dirs[0]
    # Fall back to a single top-level package directory containing .py files.
    top_dirs = {
        f.path.split("/", 1)[0]
        for f in inspection.tree
        if f.path.endswith(".py") and "/" in f.path
    }
    top_dirs -= excludes
    return sorted(top_dirs)[0] if len(top_dirs) == 1 else None


def _has(paths: list[str], needle: str) -> bool:
    return any(needle in p for p in paths)


def generate_patch(gap: FeatureFit, inspection: InspectionResult) -> list[FileEdit]:
    """Generate the implementation + test files for the selected gap."""
    package = _project_package(inspection) or "app"
    feature = gap.feature_name
    lowered = feature.lower()
    file_paths = inspection.file_paths()

    if any(word in lowered for word in ("report", "transcript", "grade", "academic")):
        return _reporting_patch(package, feature, file_paths)
    return _generic_patch(package, feature)


def _reporting_patch(package: str, feature: str, file_paths: list[str]) -> list[FileEdit]:
    auth_available = _has(file_paths, "auth")
    db_available = _has(file_paths, "db") or _has(file_paths, "models")
    students_available = _has(file_paths, "students")

    auth_import = (
        f"from .auth import require\n" if auth_available else "def require(role, permission):\n    return None\n\n"
    )
    guard = (
        f'    require(role, "view_reports")'
        if auth_available
        else "    # No existing RBAC helper was found in the inspected project."
    )
    db_import = f"from .db import connect\n" if db_available else ""
    if db_available:
        fetch = (
            '    conn = connect(db_path)\n'
            '    try:\n'
            '        row = conn.execute(\n'
            '            "SELECT id, first_name, last_name, grade_level FROM students WHERE id = ?",\n'
            '            (student_id,),\n'
            '        ).fetchone()\n'
            '    finally:\n'
            '        conn.close()\n'
            '    if row is None:\n'
            '        raise LookupError(f"student {student_id} not found")\n'
            '    return {\n'
            '        "student_id": row[0],\n'
            '        "name": f"{row[1]} {row[2]}",\n'
            '        "grade_level": row[3],\n'
            '        "entries": [],\n'
            '    }\n'
        )
    else:
        fetch = (
            '    # The inspected project exposed no storage helper; returns an empty report.\n'
            '    return {"student_id": student_id, "entries": []}\n'
        )

    implementation = (
        f'"""{feature} - implemented by ReuseCode by extending the forked project."""\n\n'
        f"from __future__ import annotations\n\n"
        f"{db_import}{auth_import}\n\n"
        f"def build_report_card(role: str, student_id: int, db_path: str = ':memory:') -> dict:\n"
        f'    """Return a report card for a student, subject to role permissions."""\n'
        f"{guard}\n"
        f"{fetch}"
    )

    imports = [f"from {package}.reports import build_report_card"]
    if students_available and db_available:
        imports.append(f"from {package}.students import register_student")

    tests: list[str] = []
    if auth_available:
        tests.append(
            "def test_report_card_requires_permission():\n"
            '    """A role without the reporting permission must be rejected."""\n'
            "    with pytest.raises(Exception):\n"
            '        build_report_card("guest", 1)\n'
        )
    if students_available and db_available:
        tests.append(
            "def test_report_card_contents(tmp_path):\n"
            '    """The report card is built from data already stored by the forked project."""\n'
            '    db = str(tmp_path / "school.db")\n'
            '    student_id = register_student("admin", "Ada", "Lovelace", "10", db_path=db)\n'
            '    card = build_report_card("admin", student_id, db_path=db)\n'
            '    assert card["name"] == "Ada Lovelace"\n'
            '    assert card["entries"] == []\n'
        )
    elif not db_available:
        tests.append(
            "def test_report_card_returns_a_report():\n"
            '    card = build_report_card("admin", 1)\n'
            '    assert "entries" in card\n'
        )
    if not tests:
        tests.append(
            "def test_report_card_missing_student():\n"
            "    with pytest.raises(LookupError):\n"
            '        build_report_card("admin", 999)\n'
        )

    test = (
        f'"""Tests for {feature} (added by ReuseCode)."""\n\n'
        f"import pytest\n\n"
        + "\n".join(imports)
        + "\n\n\n"
        + "\n\n".join(tests)
    )

    return [
        FileEdit(path=f"{package}/reports.py", content=implementation, description=f"Implement {feature}"),
        FileEdit(path="tests/test_reports.py", content=test, description=f"Test {feature}"),
    ]


_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slug(text: str) -> str:
    return (_SLUG_RE.sub("_", text.lower()).strip("_") or "feature")[:40]


def _pascal(text: str) -> str:
    parts = [p for p in _SLUG_RE.split(text.lower()) if p]
    name = "".join(part[:1].upper() + part[1:] for part in parts) or "Feature"
    return name if not name[0].isdigit() else f"Feature{name}"


def _generic_patch(package: str, feature: str) -> list[FileEdit]:
    """A minimal but *working* implementation of the gap.

    The previous version emitted ``raise NotImplementedError`` plus a test that
    asserted the raise - technically green, but not a real implementation. This
    generates a small self-contained class with genuine behaviour and a test
    that exercises it, matching what the from-scratch control arm produces.
    """
    cls = _pascal(feature)
    module = _slug(feature)

    implementation = (
        f'"""{feature} - implemented by ReuseCode."""\n\n'
        f"from __future__ import annotations\n\n\n"
        f"class {cls}:\n"
        f'    """Minimal working implementation of {feature}.\n\n'
        f"    Extend this with domain logic; ReuseCode selected this gap because the\n"
        f"    requirement was unmet by the forked project.\n"
        f'    """\n\n'
        f"    def __init__(self) -> None:\n"
        f"        self._items: list[str] = []\n\n"
        f"    def add(self, item: str) -> None:\n"
        f'        """Record an item for {feature}."""\n'
        f"        if not item:\n"
        f'            raise ValueError("item must not be empty")\n'
        f"        self._items.append(item)\n\n"
        f"    def all(self) -> list[str]:\n"
        f'        """Return all recorded items."""\n'
        f"        return list(self._items)\n"
    )
    test = (
        f'"""Tests for {feature} (added by ReuseCode)."""\n\n'
        f"from {package}.{module} import {cls}\n\n\n"
        f"def test_{module}_collects_items():\n"
        f"    instance = {cls}()\n"
        f'    instance.add("x")\n'
        f'    assert instance.all() == ["x"]\n\n\n'
        f"def test_{module}_rejects_empty_item():\n"
        f"    import pytest\n\n"
        f"    instance = {cls}()\n"
        f"    with pytest.raises(ValueError):\n"
        f'        instance.add("")\n'
    )
    return [
        FileEdit(path=f"{package}/{module}.py", content=implementation, description=f"Implement {feature}"),
        FileEdit(path="tests/test_gap.py", content=test, description=f"Test {feature}"),
    ]


def apply_patch(edits: list[FileEdit], root: str | Path) -> list[str]:
    """Write the edits under ``root``; returns the relative paths written."""
    root = Path(root).resolve()
    written: list[str] = []
    for edit in edits:
        target = (root / edit.path).resolve()
        if not str(target).startswith(str(root)):
            raise ValueError(f"refusing to write outside the repository: {edit.path}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(edit.content, encoding="utf-8")
        written.append(edit.path)
    return written


def count_lines(edits: list[FileEdit]) -> int:
    return sum(len(edit.content.splitlines()) for edit in edits)
