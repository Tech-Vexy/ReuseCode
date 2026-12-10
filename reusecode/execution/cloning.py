"""Repository acquisition.

Two paths:

* :func:`clone_repository` - a shallow ``git clone`` of a real repository.
  The credential (if any) is injected through Git's ``GIT_CONFIG_*``
  environment variables, so it never appears in the process argument list and
  is never written to disk by ReuseCode.
* :func:`materialize_fixture` - writes a bundled fixture repository to disk so
  the full discover -> fork -> test loop can be demonstrated without network.
"""

from __future__ import annotations

import base64
import re
import shutil
from pathlib import Path

from pydantic import BaseModel

from ..config import Settings
from .runner import CommandPolicy, run_command

__all__ = [
    "CloneResult",
    "clone_repository",
    "materialize_fixture",
    "get_head_sha",
    "reset_dir",
    "validate_full_name",
]

_FULL_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class CloneResult(BaseModel):
    full_name: str
    dest: str
    success: bool
    mode: str  # "git" | "fixture"
    commit_sha: str | None = None
    message: str = ""


def validate_full_name(full_name: str) -> str:
    if not _FULL_NAME_RE.match(full_name):
        raise ValueError(f"invalid repository name: {full_name!r} (expected owner/name)")
    # The character class above legitimately allows "." and "-", so reject
    # traversal segments explicitly ("." / ".." must never appear as a segment).
    if any(segment in {".", ".."} for segment in full_name.split("/")):
        raise ValueError(f"invalid repository name: {full_name!r} (expected owner/name)")
    return full_name


def _prepare_dest(dest: Path) -> None:
    if dest.exists() and any(dest.iterdir()):
        raise FileExistsError(f"destination already exists and is not empty: {dest}")
    dest.mkdir(parents=True, exist_ok=True)


def _git_env(token: str | None, host: str) -> dict[str, str]:
    """Inject an auth header via env so the token never reaches argv."""
    if not token:
        return {}
    if host == "bitbucket.org":
        # Bitbucket git-over-HTTPS uses Basic auth: access tokens and app
        # passwords authenticate as the literal username "x-token-auth".
        credentials = base64.b64encode(f"x-token-auth:{token}".encode()).decode()
        auth = f"Basic {credentials}"
    else:
        auth = f"Bearer {token}"
    return {
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": f"http.https://{host}/.extraheader",
        "GIT_CONFIG_VALUE_0": f"Authorization: {auth}",
    }


def clone_repository(
    full_name: str,
    dest: str | Path,
    settings: Settings,
    *,
    host: str = "github.com",
    token: str | None = None,
) -> CloneResult:
    """Shallow-clone a repository into ``dest``."""
    validate_full_name(full_name)
    dest = Path(dest)
    try:
        _prepare_dest(dest)
    except FileExistsError as exc:
        return CloneResult(full_name=full_name, dest=str(dest), success=False, mode="git", message=str(exc))

    url = f"https://{host}/{full_name}.git"
    policy = CommandPolicy(timeout=settings.command_timeout, extra_env=_git_env(token, host))
    result = run_command(
        ["git", "clone", "--depth", str(settings.clone_depth), "--single-branch", url, str(dest)],
        cwd=dest.parent,
        policy=policy,
    )
    if not result.ok:
        return CloneResult(
            full_name=full_name,
            dest=str(dest),
            success=False,
            mode="git",
            message=f"git clone failed: {result.stderr.strip()[:400] or result.policy_note}",
        )
    return CloneResult(
        full_name=full_name,
        dest=str(dest),
        success=True,
        mode="git",
        commit_sha=get_head_sha(dest),
        message="cloned",
    )


def get_head_sha(dest: str | Path) -> str | None:
    """Return the checked-out commit SHA, or ``None`` if this is not a git tree."""
    dest = Path(dest)
    if not (dest / ".git").exists():
        return None
    result = run_command(["git", "rev-parse", "HEAD"], cwd=dest, policy=CommandPolicy(timeout=30))
    if result.ok:
        return result.stdout.strip() or None
    return None


def materialize_fixture(
    full_name: str,
    dest: str | Path,
    *,
    fixtures: dict | None = None,
) -> CloneResult:
    """Write a bundled fixture repository to ``dest`` as a working checkout."""
    validate_full_name(full_name)
    if fixtures is None:
        from ..fixtures.offline_github import FIXTURES

        fixtures = FIXTURES

    files = fixtures.get("files", {}).get(full_name)
    if files is None:
        return CloneResult(
            full_name=full_name, dest=str(dest), success=False, mode="fixture", message="no fixture for repository"
        )

    dest = Path(dest)
    try:
        _prepare_dest(dest)
    except FileExistsError as exc:
        return CloneResult(full_name=full_name, dest=str(dest), success=False, mode="fixture", message=str(exc))

    for rel, content in files.items():
        target = (dest / rel).resolve()
        if not target.is_relative_to(dest.resolve()):  # path traversal guard
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    return CloneResult(
        full_name=full_name,
        dest=str(dest),
        success=True,
        mode="fixture",
        commit_sha=fixtures.get("commit_shas", {}).get(full_name),
        message="materialized from fixture",
    )


def reset_dir(path: str | Path) -> None:
    """Remove a directory tree (used to retry a candidate cleanly)."""
    target = Path(path)
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
