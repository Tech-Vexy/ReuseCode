"""Deterministic offline Bitbucket repository fixtures.

Same contract as :mod:`reusecode.fixtures.offline_github` — the connector
protocol consumes GitHub-shaped payloads — but the repositories live on
bitbucket.org under workspace/repo slugs, modelling internal-workspace
("reuse internal code first") discovery results.

* ``acme/attendance-sync``   - focused offline-first attendance library
* ``northwind/reportforge``  - reporting service skeleton
* ``acme/classroom-kit``     - thin starter template
"""

from __future__ import annotations

from typing import Any

_ATTENDANCE_README = """# attendance-sync

Offline-first attendance tracking for a single school. Syncs to a local
SQLite file and exports CSV for the office admin.

## Features
- Student check-in / check-out with role-based access control
- SQLite storage, works without network
- CSV export for reporting

## Usage
```
pip install -r requirements.txt
python -m attendance_sync.cli mark --student 42 --status present
```

## License
MIT
"""

_ATTENDANCE_INIT = '''"""attendance-sync - offline-first attendance tracking."""

__version__ = "1.2.0"
'''

_ATTENDANCE_DB = '''"""SQLite storage for attendance records."""

from __future__ import annotations

import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS attendance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    status TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
"""


def connect(path: str = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn
'''

_ATTENDANCE_AUTH = '''"""Role-based access control for attendance actions."""

PERMISSIONS: dict[str, set[str]] = {
    "admin": {"mark", "export", "manage_users"},
    "teacher": {"mark", "view"},
    "guardian": {"view"},
}


def has_permission(role: str, permission: str) -> bool:
    return permission in PERMISSIONS.get(role, set())
'''

_ATTENDANCE_CLI = '''"""Command line entrypoint."""

from __future__ import annotations

import argparse

from .auth import has_permission
from .db import connect


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="attendance-sync")
    sub = parser.add_subparsers(dest="command", required=True)
    mark = sub.add_parser("mark")
    mark.add_argument("--student", type=int, required=True)
    mark.add_argument("--status", default="present")
    mark.add_argument("--role", default="teacher")
    args = parser.parse_args(argv)

    if args.command == "mark" and has_permission(args.role, "mark"):
        conn = connect()
        conn.execute(
            "INSERT INTO attendance (student_id, status, recorded_at) VALUES (?, ?, datetime('now'))",
            (args.student, args.status),
        )
        conn.commit()
        print(f"marked student {args.student} {args.status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

_ATTENDANCE_TESTS = '''from attendance_sync.auth import has_permission


def test_teacher_can_mark():
    assert has_permission("teacher", "mark")


def test_guardian_cannot_mark():
    assert not has_permission("guardian", "mark")
'''

_REPORTFORGE_README = """# reportforge

Internal reporting service skeleton. Generates term reports from grade
exports; REST API planned.

## Status
Early skeleton - data model only, no report generation yet.
"""

_REPORTFORGE_MODELS = '''"""Data models for report generation."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class TermReport:
    student_id: int
    term: str
    grades: dict[str, float]
'''

_CLASSROOM_README = """# classroom-kit

Starter template for internal classroom tooling. Flask app with a single
admin page; authentication not yet implemented.
"""

_CLASSROOM_APP = '''from flask import Flask

app = Flask(__name__)


@app.route("/")
def index():
    return "classroom-kit"
'''


def _repo(
    full_name: str,
    description: str,
    *,
    language: str | None,
    stars: int,
    license_id: str | None,
    pushed_at: str,
    size_kb: int,
    topics: list[str],
    branch: str = "main",
) -> dict[str, Any]:
    return {
        "full_name": full_name,
        "html_url": f"https://bitbucket.org/{full_name}",
        "description": description,
        "language": language,
        "stargazers_count": stars,
        "forks_count": max(1, stars // 20),
        "open_issues_count": max(0, stars // 40),
        "license": {"spdx_id": license_id} if license_id else None,
        "default_branch": branch,
        "size": size_kb,
        "pushed_at": pushed_at,
        "created_at": "2023-05-01T00:00:00Z",
        "archived": False,
        "topics": topics,
    }


_REPOS: dict[str, dict[str, Any]] = {
    "acme/attendance-sync": _repo(
        "acme/attendance-sync",
        "Offline-first attendance tracking with SQLite and role-based access",
        language="Python",
        stars=84,
        license_id="MIT",
        pushed_at="2026-11-28T09:00:00Z",
        size_kb=900,
        topics=["attendance", "sqlite", "offline", "school"],
    ),
    "northwind/reportforge": _repo(
        "northwind/reportforge",
        "Internal reporting service skeleton for term reports",
        language="Python",
        stars=31,
        license_id=None,
        pushed_at="2026-06-14T09:00:00Z",
        size_kb=1_400,
        topics=["reporting", "service", "skeleton"],
    ),
    "acme/classroom-kit": _repo(
        "acme/classroom-kit",
        "Starter template for internal classroom tooling",
        language="Python",
        stars=12,
        license_id="MIT",
        pushed_at="2025-09-30T09:00:00Z",
        size_kb=210,
        topics=["starter", "template", "flask"],
    ),
}

_TREES: dict[str, list[dict[str, Any]]] = {
    "acme/attendance-sync": [
        {"path": "README.md", "type": "blob", "size": 800},
        {"path": "LICENSE", "type": "blob", "size": 1080},
        {"path": "requirements.txt", "type": "blob", "size": 60},
        {"path": "pyproject.toml", "type": "blob", "size": 300},
        {"path": "attendance_sync", "type": "tree", "size": 0},
        {"path": "attendance_sync/__init__.py", "type": "blob", "size": 90},
        {"path": "attendance_sync/db.py", "type": "blob", "size": 650},
        {"path": "attendance_sync/auth.py", "type": "blob", "size": 500},
        {"path": "attendance_sync/cli.py", "type": "blob", "size": 1100},
        {"path": "tests", "type": "tree", "size": 0},
        {"path": "tests/test_auth.py", "type": "blob", "size": 260},
    ],
    "northwind/reportforge": [
        {"path": "README.md", "type": "blob", "size": 420},
        {"path": "reportforge", "type": "tree", "size": 0},
        {"path": "reportforge/models.py", "type": "blob", "size": 700},
        {"path": "pyproject.toml", "type": "blob", "size": 280},
    ],
    "acme/classroom-kit": [
        {"path": "README.md", "type": "blob", "size": 300},
        {"path": "app.py", "type": "blob", "size": 220},
        {"path": "requirements.txt", "type": "blob", "size": 30},
        {"path": "LICENSE", "type": "blob", "size": 1080},
    ],
}

_FILES: dict[str, dict[str, str]] = {
    "acme/attendance-sync": {
        "README.md": _ATTENDANCE_README,
        "LICENSE": "MIT License\n\nCopyright (c) 2024 Acme\n\nPermission is hereby granted, free of charge...",
        "requirements.txt": "pytest==8.2.0\n",
        "pyproject.toml": '[project]\nname = "attendance-sync"\nversion = "1.2.0"\nrequires-python = ">=3.11"\n',
        "attendance_sync/__init__.py": _ATTENDANCE_INIT,
        "attendance_sync/db.py": _ATTENDANCE_DB,
        "attendance_sync/auth.py": _ATTENDANCE_AUTH,
        "attendance_sync/cli.py": _ATTENDANCE_CLI,
        "tests/test_auth.py": _ATTENDANCE_TESTS,
    },
    "northwind/reportforge": {
        "README.md": _REPORTFORGE_README,
        "reportforge/models.py": _REPORTFORGE_MODELS,
        "pyproject.toml": '[project]\nname = "reportforge"\nversion = "0.1.0"\n',
    },
    "acme/classroom-kit": {
        "README.md": _CLASSROOM_README,
        "LICENSE": "MIT License\n\nCopyright (c) 2025 Acme\n\nPermission is hereby granted, free of charge...",
        "app.py": _CLASSROOM_APP,
        "requirements.txt": "Flask==3.0.3\n",
    },
}

_RELEASES: dict[str, list[dict[str, Any]]] = {
    "acme/attendance-sync": [{"tag_name": "v1.2.0", "published_at": "2026-11-20T09:00:00Z"}],
}

FIXTURES: dict[str, Any] = {
    "repos": _REPOS,
    "trees": _TREES,
    "files": _FILES,
    "releases": _RELEASES,
    "commit_shas": {
        "acme/attendance-sync": "bb01bb02bb03bb04bb05bb06bb07bb08bb09bb10",
        "northwind/reportforge": "cc01cc02cc03cc04cc05cc06cc07cc08cc09cc10",
        "acme/classroom-kit": "dd01dd02dd03dd04dd05dd06dd07dd08dd09dd10",
    },
}
