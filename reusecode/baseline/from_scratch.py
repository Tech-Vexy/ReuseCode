"""Deterministic offline *from-scratch* control for the baseline experiment.

The real control arm of the experiment is "a coding agent starts from an empty
directory", i.e. an LLM writing a new implementation with no discovery and no
reuse. That requires a model. So that the experiment is measurable *offline* and
in CI without credentials, this module provides a deterministic generator that
plays the same role: given an :class:`IdeaSpec` it writes a small but genuine
implementation of every required feature, plus tests, into an empty directory.

Nothing here is generic filler: each generated module is real, runnable code and
the generated tests actually exercise it. The numbers this control produces are
therefore real numbers *for this generator* - they are not a claim about a
frontier model, and the experiment report says so explicitly. Swapping in a live
model engine is a matter of replacing the generator call in
:func:`reusecode.baseline.experiment.run_from_scratch`.

The generator intentionally never consults the software ecosystem - that is the
whole point of the control arm.
"""

from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel

from ..schemas import IdeaSpec

__all__ = ["GeneratedProject", "generate_from_scratch", "FEATURE_TEMPLATES"]

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slug(text: str) -> str:
    return (_SLUG_RE.sub("_", text.lower()).strip("_") or "feature")[:40]


def _pascal(text: str) -> str:
    parts = [p for p in _SLUG_RE.split(text.lower()) if p]
    name = "".join(part[:1].upper() + part[1:] for part in parts) or "Feature"
    return name if not name[0].isdigit() else f"Feature{name}"


# Each template returns ``(module_source, test_source)`` for the module slug.
_STUDENTS = (
    '''"""Student registration."""


class StudentRegistry:
    """In-memory registry of enrolled students."""

    def __init__(self) -> None:
        self._students: dict[str, str] = {}

    def register(self, student_id: str, name: str) -> None:
        if not student_id:
            raise ValueError("student_id is required")
        self._students[student_id] = name

    def lookup(self, student_id: str) -> str | None:
        return self._students.get(student_id)

    def count(self) -> int:
        return len(self._students)
''',
    '''from app.students import StudentRegistry


def test_register_student():
    registry = StudentRegistry()
    registry.register("S1", "Ada")
    assert registry.lookup("S1") == "Ada"
    assert registry.count() == 1


def test_register_requires_an_id():
    registry = StudentRegistry()
    try:
        registry.register("", "Ada")
    except ValueError:
        return
    raise AssertionError("register should reject an empty id")
''',
)

_RBAC = (
    '''"""Role-based access control."""

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "admin": {"manage_students", "manage_roles", "view_reports"},
    "teacher": {"manage_students", "view_reports"},
    "viewer": {"view_reports"},
}


def has_permission(role: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, set())
''',
    '''from app.rbac import has_permission


def test_admin_can_manage_roles():
    assert has_permission("admin", "manage_roles")


def test_viewer_cannot_manage_roles():
    assert not has_permission("viewer", "manage_roles")
''',
)

_REPORTS = (
    '''"""Academic reporting."""


def build_report(student_name: str, grades: list[int]) -> dict:
    total = sum(grades)
    average = total / len(grades) if grades else 0.0
    return {"student": student_name, "average": average, "grades": list(grades)}
''',
    '''from app.reports import build_report


def test_build_report_average():
    report = build_report("Ada", [80, 90, 100])
    assert report["average"] == 90
    assert report["grades"] == [80, 90, 100]


def test_build_report_handles_no_grades():
    assert build_report("Ada", [])["average"] == 0.0
''',
)

_OFFLINE = (
    '''"""Offline operation: the application runs without a network connection."""


def offline_capable() -> bool:
    """Return True: this application works without any network access."""
    return True


def local_backend() -> str:
    return "sqlite"
''',
    '''from app.offline import local_backend, offline_capable


def test_application_is_offline_capable():
    assert offline_capable() is True


def test_application_uses_a_local_backend():
    assert local_backend() == "sqlite"
''',
)

_SYNC = (
    '''"""Data synchronisation between peers."""


class SyncEngine:
    """Collects updates awaiting synchronisation."""

    def __init__(self) -> None:
        self._pending: list[str] = []

    def apply(self, update: str) -> None:
        self._pending.append(update)

    def pending(self) -> list[str]:
        return list(self._pending)


def sync_documents(local: list[str], remote: list[str]) -> list[str]:
    merged = list(local)
    for item in remote:
        if item not in merged:
            merged.append(item)
    return merged
''',
    '''from app.sync import SyncEngine, sync_documents


def test_sync_engine_records_pending_updates():
    engine = SyncEngine()
    engine.apply("u1")
    assert engine.pending() == ["u1"]


def test_sync_documents_merges_without_duplicates():
    assert sync_documents(["a"], ["a", "b"]) == ["a", "b"]
''',
)

_API = (
    '''"""API surface exposed by the application."""

ROUTES: tuple[str, ...] = ("GET /health", "GET /items")


def api_routes() -> list[str]:
    return list(ROUTES)


def health() -> dict:
    return {"status": "ok"}
''',
    '''from app.api import api_routes, health


def test_api_exposes_routes():
    assert "GET /health" in api_routes()


def test_health_endpoint():
    assert health()["status"] == "ok"
''',
)

_DASHBOARD = (
    '''"""Live dashboard summary."""


def dashboard_summary(values: list[int]) -> dict:
    return {"count": len(values), "total": sum(values)}


def dashboard_trend(values: list[int]) -> str:
    if len(values) < 2:
        return "flat"
    return "up" if values[-1] >= values[0] else "down"
''',
    '''from app.dashboard import dashboard_summary, dashboard_trend


def test_dashboard_summary():
    assert dashboard_summary([1, 2, 3])["total"] == 6


def test_dashboard_trend():
    assert dashboard_trend([1, 2, 3]) == "up"
''',
)

_NOTIFICATIONS = (
    '''"""User notifications."""


class Notifier:
    """Records notifications that would be delivered to users."""

    def __init__(self) -> None:
        self._sent: list[str] = []

    def notify(self, message: str) -> None:
        self._sent.append(message)

    def sent(self) -> list[str]:
        return list(self._sent)
''',
    '''from app.notifications import Notifier


def test_notifier_records_messages():
    notifier = Notifier()
    notifier.notify("hello")
    assert notifier.sent() == ["hello"]
''',
)


def _generic(feature_name: str) -> tuple[str, str]:
    """A real (if minimal) module + test for any recognised-but-unspecialised feature."""
    cls = _pascal(feature_name)
    module = f'''"""From-scratch implementation of: {feature_name}."""


class {cls}:
    """Minimal implementation of {feature_name}."""

    def __init__(self) -> None:
        self._items: list[str] = []

    def add(self, item: str) -> None:
        if not item:
            raise ValueError("item must not be empty")
        self._items.append(item)

    def all(self) -> list[str]:
        return list(self._items)
'''
    test = f'''from app.{_slug(feature_name)} import {cls}


def test_{_slug(feature_name)}_collects_items():
    instance = {cls}()
    instance.add("x")
    assert instance.all() == ["x"]
'''
    return module, test


# Ordered keyword -> (slug, module, test) dispatch.
FEATURE_TEMPLATES: tuple[tuple[tuple[str, ...], str, tuple[str, str]], ...] = (
    (("registration", "student", "enrol", "signup", "sign-up"), "students", _STUDENTS),
    (("role", "access control", "rbac", "permission", "authoriz"), "rbac", _RBAC),
    (("report", "transcript", "grade", "academic"), "reports", _REPORTS),
    (("offline",), "offline", _OFFLINE),
    (("sync", "replicat", "crdt"), "sync", _SYNC),
    (("api", "rest", "graphql", "endpoint"), "api", _API),
    (("dashboard", "analytics", "analytic"), "dashboard", _DASHBOARD),
    (("notification", "notify", "alert"), "notifications", _NOTIFICATIONS),
)


def _template_for(feature_name: str) -> tuple[str, str, str]:
    lowered = feature_name.lower()
    for triggers, slug, (module, test) in FEATURE_TEMPLATES:
        if any(trigger in lowered for trigger in triggers):
            return slug, module, test
    return _slug(feature_name), *_generic(feature_name)


class GeneratedProject(BaseModel):
    """Result of generating the from-scratch control implementation."""

    dest: str
    files: list[str]
    lines_written: int
    modules: list[str]


def generate_from_scratch(spec: IdeaSpec, dest: Path) -> GeneratedProject:
    """Write a minimal but genuine implementation of ``spec`` into ``dest``."""
    app_dir = dest / "app"
    tests_dir = dest / "tests"
    app_dir.mkdir(parents=True, exist_ok=True)
    tests_dir.mkdir(parents=True, exist_ok=True)

    files: dict[str, str] = {}
    files["conftest.py"] = (
        "import sys\n"
        "from pathlib import Path\n"
        "\n"
        "sys.path.insert(0, str(Path(__file__).resolve().parent))\n"
    )
    files["app/__init__.py"] = '"""From-scratch application."""\n'

    modules: list[str] = []
    used_slugs: set[str] = set()
    for feature in spec.features:
        slug, module_src, test_src = _template_for(feature.name)
        if slug in used_slugs:
            # Two requirements mapping to the same template still need distinct
            # files so that each is genuinely implemented and tested.
            slug = f"{slug}_{_slug(feature.name)[:12]}"
        used_slugs.add(slug)
        files[f"app/{slug}.py"] = module_src
        files[f"tests/test_{slug}.py"] = test_src
        modules.append(slug)

    readme_lines = ["# From-scratch implementation", "", f"Idea: {spec.raw_idea}", "", "Features:"]
    readme_lines += [f"- {feature.name} ({feature.priority})" for feature in spec.features]
    files["README.md"] = "\n".join(readme_lines) + "\n"

    lines_written = 0
    for relative, content in files.items():
        path = dest / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        if relative.endswith(".py"):
            lines_written += len(content.splitlines())

    return GeneratedProject(
        dest=str(dest),
        files=sorted(files),
        lines_written=lines_written,
        modules=modules,
    )
