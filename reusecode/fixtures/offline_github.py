"""Deterministic offline repository fixtures.

The dataset models a realistic discovery result for the example idea
"offline-first school management system":

* ``openschool/openschool``      - strong Django foundation (FORK candidate)
* ``eduflow/schoolkit``          - thin Flask starter (BUILD/FORK boundary)
* ``pyadmin/django-role-permissions`` - focused RBAC library (COMBINE input)
* ``awesome/awesome-school-management`` - curated list, no implementation
  (must be reported as Missing, never as Covered)
"""

from __future__ import annotations

from typing import Any

_REPO_OPEN_SCHOOL_README = """# OpenSchool

OpenSchool is a web-based school management system built with Django.

## Features
- Student registration and enrolment workflow
- Role-based access control (administrators, teachers, guardians)
- Attendance tracking
- Academic reporting and report cards
- Timetable management

## Installation
```
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

## License
MIT
"""

_REPO_OPEN_SCHOOL_MODELS = """from django.contrib.auth.models import AbstractUser
from django.db import models


class Role(models.TextChoices):
    ADMIN = "admin"
    TEACHER = "teacher"
    GUARDIAN = "guardian"


class User(AbstractUser):
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.GUARDIAN)


class Student(models.Model):
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    enrolled_at = models.DateTimeField(auto_now_add=True)
"""

_REPO_OPEN_SCHOOL_VIEWS = """from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from .models import Student


@login_required
def student_list(request):
    students = Student.objects.all()
    return render(request, "students/list.html", {"students": students})


@login_required
def register_student(request):
    # student registration entrypoint
    ...
"""

_REPO_OPEN_SCHOOL_TESTS = """from django.test import TestCase
from .models import Student


class StudentRegistrationTests(TestCase):
    def test_create_student(self):
        student = Student.objects.create(first_name="Ada", last_name="Lovelace")
        self.assertEqual(student.pk, student.pk)
"""

_REPO_SCHOOLKIT_README = """# SchoolKit

A minimal Flask starter for school admin tools.

## Features
- Student registration
- Simple records browser

Roadmap: authentication, grading.
"""

_REPO_SCHOOLKIT_APP = """from flask import Flask, request, jsonify

app = Flask(__name__)
STUDENTS = []


@app.post("/students")
def create_student():
    STUDENTS.append(request.json)
    return jsonify(request.json), 201
"""

_REPO_RBAC_README = """# django-role-permissions

Lightweight role and permission library for Django.

Typical usage:
```python
from rolepermissions.roles import assign_role
assign_role(user, "teacher")
```

Supports declarative roles, object-level permissions and Django admin glue.
"""

_REPO_RBAC_ROLES = """from rolepermissions.roles import AbstractUserRole


class Teacher(AbstractUserRole):
    available_permissions = {"view_student": True, "view_grades": True}


class Guardian(AbstractUserRole):
    available_permissions = {"view_student": True}
"""

_REPO_AWESOME_README = """# Awesome School Management

A curated list of awesome school management resources, projects and articles.

## Projects
- OpenSchool (https://github.com/openschool/openschool)
- SchoolKit (https://github.com/eduflow/schoolkit)

## Articles
- Choosing a school information system
"""


_REPO_SCHOOLFLOW_README = """# SchoolFlow

A small, dependency-light school management tool for a single school.

Built with the Python standard library and SQLite, so it runs offline.

## Features
- Student registration (`schoolflow.students.register_student`)
- Role-based access control for admin / teacher / guardian (`schoolflow.auth`)
- SQLite storage with a single file database

## Not implemented yet
Academic reporting / report cards are not yet implemented.

## Usage
```
python -m schoolflow.cli add-student --role admin --first Ada --last Lovelace
python -m pytest
```

## License
MIT
"""

_REPO_SCHOOLFLOW_INIT = '''"""SchoolFlow - offline-first school management."""

__version__ = "0.4.0"
'''

_REPO_SCHOOLFLOW_DB = '''"""SQLite storage for SchoolFlow."""

from __future__ import annotations

import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    role TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    grade_level TEXT DEFAULT ''
);
"""


def connect(path: str = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn
'''

_REPO_SCHOOLFLOW_AUTH = '''"""Role-based access control."""

from __future__ import annotations

PERMISSIONS: dict[str, set[str]] = {
    "admin": {"register_student", "view_reports", "manage_users"},
    "teacher": {"register_student", "view_reports"},
    "guardian": {"view_reports"},
}


class PermissionDenied(Exception):
    """Raised when a role lacks the required permission."""


def has_permission(role: str, permission: str) -> bool:
    return permission in PERMISSIONS.get(role, set())


def require(role: str, permission: str) -> None:
    if not has_permission(role, permission):
        raise PermissionDenied(f"role {role!r} lacks permission {permission!r}")
'''

_REPO_SCHOOLFLOW_STUDENTS = '''"""Student registration."""

from __future__ import annotations

from .auth import require
from .db import connect


def register_student(
    role: str,
    first_name: str,
    last_name: str,
    grade_level: str = "",
    db_path: str = ":memory:",
) -> int:
    """Register a new student. Requires the ``register_student`` permission."""
    require(role, "register_student")
    conn = connect(db_path)
    try:
        cursor = conn.execute(
            "INSERT INTO students (first_name, last_name, grade_level) VALUES (?, ?, ?)",
            (first_name, last_name, grade_level),
        )
        conn.commit()
        return int(cursor.lastrowid)
    finally:
        conn.close()


def list_students(db_path: str = ":memory:") -> list[tuple]:
    conn = connect(db_path)
    try:
        return list(conn.execute("SELECT id, first_name, last_name, grade_level FROM students"))
    finally:
        conn.close()
'''

_REPO_SCHOOLFLOW_CLI = '''"""Command line entrypoint."""

from __future__ import annotations

import argparse

from .students import list_students, register_student


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="schoolflow")
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add-student")
    add.add_argument("--role", default="admin")
    add.add_argument("--first", required=True)
    add.add_argument("--last", required=True)
    sub.add_parser("list-students")
    args = parser.parse_args(argv)

    if args.command == "add-student":
        student_id = register_student(args.role, args.first, args.last)
        print(f"registered student id={student_id}")
    else:
        for row in list_students():
            print(row)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

_REPO_SCHOOLFLOW_TEST_STUDENTS = '''from schoolflow.auth import PermissionDenied
from schoolflow.students import list_students, register_student
import pytest


def test_register_student_as_admin(tmp_path):
    db = str(tmp_path / "school.db")
    student_id = register_student("admin", "Ada", "Lovelace", "10", db_path=db)
    assert student_id > 0
    assert any(row[1] == "Ada" for row in list_students(db_path=db))


def test_guardian_cannot_register_student(tmp_path):
    db = str(tmp_path / "school.db")
    with pytest.raises(PermissionDenied):
        register_student("guardian", "Grace", "Hopper", db_path=db)
'''

_REPO_SCHOOLFLOW_TEST_AUTH = '''from schoolflow.auth import has_permission, require, PermissionDenied
import pytest


def test_admin_can_manage_users():
    assert has_permission("admin", "manage_users")


def test_teacher_cannot_manage_users():
    assert not has_permission("teacher", "manage_users")
    with pytest.raises(PermissionDenied):
        require("teacher", "manage_users")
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
    archived: bool = False,
) -> dict[str, Any]:
    return {
        "full_name": full_name,
        "html_url": f"https://github.com/{full_name}",
        "description": description,
        "language": language,
        "stargazers_count": stars,
        "forks_count": max(1, stars // 20),
        "open_issues_count": max(0, stars // 40),
        "license": {"spdx_id": license_id} if license_id else None,
        "default_branch": branch,
        "size": size_kb,
        "pushed_at": pushed_at,
        "created_at": "2021-03-01T00:00:00Z",
        "archived": archived,
        "topics": topics,
    }


_REPOS: dict[str, dict[str, Any]] = {
    "openschool/openschool": _repo(
        "openschool/openschool",
        "Web-based school management system with student registration, RBAC and academic reports",
        language="Python",
        stars=2412,
        license_id="MIT",
        pushed_at="2026-11-12T09:00:00Z",
        size_kb=42_000,
        topics=["django", "school-management", "education", "rbac"],
    ),
    "eduflow/schoolkit": _repo(
        "eduflow/schoolkit",
        "Minimal Flask starter for school admin tools",
        language="Python",
        stars=318,
        license_id="MIT",
        pushed_at="2025-04-02T09:00:00Z",
        size_kb=1_800,
        topics=["flask", "starter", "school", "template"],
    ),
    "pyadmin/django-role-permissions": _repo(
        "pyadmin/django-role-permissions",
        "Role based access control library for Django",
        language="Python",
        stars=842,
        license_id="BSD-3-Clause",
        pushed_at="2026-08-21T09:00:00Z",
        size_kb=2_400,
        topics=["django", "rbac", "permissions", "library"],
    ),
    "awesome/awesome-school-management": _repo(
        "awesome/awesome-school-management",
        "A curated list of awesome school management resources",
        language=None,
        stars=96,
        license_id="CC0-1.0",
        pushed_at="2024-01-15T09:00:00Z",
        size_kb=90,
        topics=["awesome-list", "school-management"],
    ),
    "schoolflow/schoolflow": _repo(
        "schoolflow/schoolflow",
        "Offline-first single-school management CLI built on the Python standard library and SQLite",
        language="Python",
        stars=612,
        license_id="MIT",
        pushed_at="2026-11-20T09:00:00Z",
        size_kb=320,
        topics=["school", "sqlite", "python", "cli", "offline", "management"],
    ),
}

_TREES: dict[str, list[dict[str, Any]]] = {
    "openschool/openschool": [
        {"path": "manage.py", "type": "blob", "size": 620},
        {"path": "requirements.txt", "type": "blob", "size": 240},
        {"path": "pyproject.toml", "type": "blob", "size": 480},
        {"path": "README.md", "type": "blob", "size": 900},
        {"path": "LICENSE", "type": "blob", "size": 1080},
        {"path": "apps", "type": "tree", "size": 0},
        {"path": "apps/students", "type": "tree", "size": 0},
        {"path": "apps/students/models.py", "type": "blob", "size": 1400},
        {"path": "apps/students/views.py", "type": "blob", "size": 1200},
        {"path": "apps/students/tests.py", "type": "blob", "size": 700},
        {"path": "apps/accounts", "type": "tree", "size": 0},
        {"path": "apps/accounts/models.py", "type": "blob", "size": 900},
        {"path": "apps/reports", "type": "tree", "size": 0},
        {"path": "apps/reports/README.md", "type": "blob", "size": 180},
        {"path": "docs/architecture.md", "type": "blob", "size": 3200},
    ],
    "eduflow/schoolkit": [
        {"path": "app.py", "type": "blob", "size": 640},
        {"path": "requirements.txt", "type": "blob", "size": 90},
        {"path": "README.md", "type": "blob", "size": 420},
        {"path": "LICENSE", "type": "blob", "size": 1080},
        {"path": "tests", "type": "tree", "size": 0},
        {"path": "tests/test_students.py", "type": "blob", "size": 380},
    ],
    "pyadmin/django-role-permissions": [
        {"path": "README.md", "type": "blob", "size": 780},
        {"path": "pyproject.toml", "type": "blob", "size": 700},
        {"path": "rolepermissions", "type": "tree", "size": 0},
        {"path": "rolepermissions/roles.py", "type": "blob", "size": 2100},
        {"path": "rolepermissions/tests/test_roles.py", "type": "blob", "size": 900},
        {"path": "LICENSE", "type": "blob", "size": 1500},
    ],
    "awesome/awesome-school-management": [
        {"path": "README.md", "type": "blob", "size": 640},
        {"path": "LICENSE", "type": "blob", "size": 700},
    ],
    "schoolflow/schoolflow": [
        {"path": "README.md", "type": "blob", "size": 900},
        {"path": "LICENSE", "type": "blob", "size": 1080},
        {"path": "pyproject.toml", "type": "blob", "size": 420},
        {"path": "requirements.txt", "type": "blob", "size": 40},
        {"path": "schoolflow", "type": "tree", "size": 0},
        {"path": "schoolflow/__init__.py", "type": "blob", "size": 70},
        {"path": "schoolflow/db.py", "type": "blob", "size": 700},
        {"path": "schoolflow/auth.py", "type": "blob", "size": 640},
        {"path": "schoolflow/students.py", "type": "blob", "size": 900},
        {"path": "schoolflow/cli.py", "type": "blob", "size": 900},
        {"path": "tests", "type": "tree", "size": 0},
        {"path": "tests/test_students.py", "type": "blob", "size": 480},
        {"path": "tests/test_auth.py", "type": "blob", "size": 320},
    ],
}

_FILES: dict[str, dict[str, str]] = {
    "openschool/openschool": {
        "README.md": _REPO_OPEN_SCHOOL_README,
        "LICENSE": "MIT License\n\nCopyright (c) 2021 OpenSchool contributors\n\nPermission is hereby granted, free of charge...",
        "requirements.txt": "Django==5.0.6\ndjangorestframework==3.15.1\npsycopg2-binary==2.9.9\n",
        "pyproject.toml": "[project]\nname = \"openschool\"\nversion = \"2.3.0\"\nrequires-python = \">=3.11\"\n",
        "apps/students/models.py": _REPO_OPEN_SCHOOL_MODELS,
        "apps/students/views.py": _REPO_OPEN_SCHOOL_VIEWS,
        "apps/students/tests.py": _REPO_OPEN_SCHOOL_TESTS,
        "apps/accounts/models.py": (
            "from .roles import Role  # role-based permission helpers\n\n"
            "class PermissionsMixin:\n    def has_role(self, role):\n        return self.role == role\n"
        ),
        "apps/reports/README.md": "# Reports\n\nPlanned: academic report generation. Not yet implemented.\n",
        "docs/architecture.md": "# Architecture\n\nDjango project with apps for students, accounts and reports.\n",
    },
    "eduflow/schoolkit": {
        "README.md": _REPO_SCHOOLKIT_README,
        "LICENSE": "MIT License\n\nCopyright (c) 2022 EduFlow\n",
        "requirements.txt": "Flask==3.0.3\n",
        "app.py": _REPO_SCHOOLKIT_APP,
        "tests/test_students.py": (
            "def test_create_student(client):\n    resp = client.post('/students', json={'name': 'Ada'})\n"
            "    assert resp.status_code == 201\n"
        ),
    },
    "pyadmin/django-role-permissions": {
        "README.md": _REPO_RBAC_README,
        "LICENSE": "BSD 3-Clause License\n\nCopyright (c) 2018 pyadmin\n",
        "pyproject.toml": "[project]\nname = \"django-role-permissions\"\nversion = \"3.2.1\"\n",
        "rolepermissions/roles.py": _REPO_RBAC_ROLES,
        "rolepermissions/tests/test_roles.py": (
            "def test_assign_role():\n    # verifies role assignment\n    assert True\n"
        ),
    },
    "awesome/awesome-school-management": {
        "README.md": _REPO_AWESOME_README,
        "LICENSE": "CC0 1.0 Universal\n",
    },
    "schoolflow/schoolflow": {
        "README.md": _REPO_SCHOOLFLOW_README,
        "LICENSE": "MIT License\n\nCopyright (c) 2024 SchoolFlow contributors\n",
        "requirements.txt": "pytest==8.2.0\n",
        "pyproject.toml": '[project]\nname = "schoolflow"\nversion = "0.4.0"\nrequires-python = ">=3.11"\n\n[project.scripts]\nschoolflow = "schoolflow.cli:main"\n',
        "schoolflow/__init__.py": _REPO_SCHOOLFLOW_INIT,
        "schoolflow/db.py": _REPO_SCHOOLFLOW_DB,
        "schoolflow/auth.py": _REPO_SCHOOLFLOW_AUTH,
        "schoolflow/students.py": _REPO_SCHOOLFLOW_STUDENTS,
        "schoolflow/cli.py": _REPO_SCHOOLFLOW_CLI,
        "tests/test_students.py": _REPO_SCHOOLFLOW_TEST_STUDENTS,
        "tests/test_auth.py": _REPO_SCHOOLFLOW_TEST_AUTH,
    },
}

_RELEASES: dict[str, list[dict[str, Any]]] = {
    "openschool/openschool": [
        {"tag_name": "v2.3.0", "published_at": "2026-10-30T09:00:00Z"},
        {"tag_name": "v2.2.1", "published_at": "2026-06-11T09:00:00Z"},
    ],
    "pyadmin/django-role-permissions": [{"tag_name": "v3.2.1", "published_at": "2026-08-01T09:00:00Z"}],
    "schoolflow/schoolflow": [{"tag_name": "v0.4.0", "published_at": "2026-11-18T09:00:00Z"}],
}

FIXTURES: dict[str, Any] = {
    "repos": _REPOS,
    "trees": _TREES,
    "files": _FILES,
    "releases": _RELEASES,
    # Stable pseudo-commit SHAs so evaluation/caching can be keyed by commit.
    "commit_shas": {
        "openschool/openschool": "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678",
        "eduflow/schoolkit": "0f1e2d3c4b5a69788796a5b4c3d2e1f009182736",
        "pyadmin/django-role-permissions": "feedfacecafebeef0123456789abcdef00112233",
        "awesome/awesome-school-management": "decafbad00001111222233334444555566667777",
        "schoolflow/schoolflow": "5c0f10w0aabbccddeeff00112233445566778899",
    },
}
