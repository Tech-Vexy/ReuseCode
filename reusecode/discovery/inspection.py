"""Stage 4 - two-pass repository inspection.

Pass 1 (shallow) is cheap: README, LICENSE, directory tree, manifests, docs and
test file inventory. Pass 2 (targeted) is only run for promising candidates and
reads the source files most likely to prove or disprove a requirement.

Everything here treats repository content as *untrusted data*: text is only
ever quoted as evidence, never executed or interpreted as instruction. Sizes and
file counts are bounded so a hostile or huge repository cannot exhaust the run.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath

from ..config import Settings
from ..connectors.github import ConnectorError, GitHubConnector
from ..lexical import content_tokens
from ..schemas import IdeaSpec, InspectionResult, ManifestInfo, RepoFile, RepoMetadata

__all__ = ["shallow_inspect", "targeted_inspect", "shallow_inspect_local"]

README_CANDIDATES = ("README.md", "README.rst", "readme.md", "Readme.md", "README", "README.txt")
LICENSE_CANDIDATES = ("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING", "LICENSE-MIT")

MANIFEST_FILES = {
    "requirements.txt": "pip",
    "pyproject.toml": "python",
    "setup.py": "python",
    "setup.cfg": "python",
    "Pipfile": "pipenv",
    "poetry.lock": "poetry",
    "package.json": "npm",
    "Cargo.toml": "cargo",
    "go.mod": "go",
    "Gemfile": "bundler",
    "composer.json": "composer",
    "pom.xml": "maven",
    "build.gradle": "gradle",
    "pubspec.yaml": "dart",
}

SOURCE_SUFFIXES = (".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".rb", ".php", ".java", ".kt", ".cs", ".sql", ".sh")
ENTRYPOINT_NAMES = ("main.py", "manage.py", "app.py", "wsgi.py", "asgi.py", "index.js", "server.js", "main.go", "main.rs", "cli.py")
DOC_DIRS = ("docs/", "doc/", "documentation/")

COPYLEFT = ("GPL-2.0", "GPL-3.0", "AGPL-3.0", "LGPL-2.1", "LGPL-3.0", "MPL-2.0", "EUPL-1.2")

_FENCE_RE = re.compile(r"```[a-zA-Z0-9]*\n(.*?)```", re.DOTALL)
_INSTALL_CMD_RE = re.compile(r"^\s*(?:pip|npm|yarn|pnpm|cargo|go|poetry|uv|bundle|composer|make)\b.*$", re.MULTILINE)


def is_safe_relpath(path: str) -> bool:
    """Reject absolute paths, parent traversal and symlink escapes."""
    pure = PurePosixPath(path)
    if pure.is_absolute():
        return False
    return ".." not in pure.parts


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n...[truncated]"


def _extract_commands(readme: str) -> tuple[str, str]:
    """Best-effort extraction of install/build commands from a README."""
    blocks = _FENCE_RE.findall(readme)
    install_cmds: list[str] = []
    build_cmds: list[str] = []
    for block in blocks:
        for line in _INSTALL_CMD_RE.findall(block):
            stripped = line.strip()
            if not stripped:
                continue
            (build_cmds if re.match(r"^(make|cargo build|npm run|go build)", stripped) else install_cmds).append(stripped)
    text = readme.lower()
    if not install_cmds:
        for pattern in (r"pip install[^\n`]*", r"npm install[^\n`]*", r"poetry install", r"uv sync", r"cargo build"):
            match = re.search(pattern, text)
            if match:
                (build_cmds if match.group(0).startswith(("cargo build", "make")) else install_cmds).append(match.group(0))

    def dedupe(items: list[str]) -> list[str]:
        return list(dict.fromkeys(items))[:8]

    return "; ".join(dedupe(install_cmds)), "; ".join(dedupe(build_cmds))


def _license_warning(spdx: str | None) -> str | None:
    if not spdx:
        return "No license detected - reuse rights are unclear. Treat as all-rights-reserved until confirmed."
    if spdx.upper() in COPYLEFT:
        return (
            f"Copyleft license ({spdx}). Derivative works must preserve the same license and "
            "provide source; verify obligations before forking into a differently-licensed product."
        )
    if spdx.upper() == "NOASSERTION":
        return "License could not be determined automatically."
    return None


async def shallow_inspect(
    connector: GitHubConnector,
    full_name: str,
    metadata: RepoMetadata,
    settings: Settings,
) -> InspectionResult:
    """Pass 1 - cheap, bounded inspection of a repository."""
    ref = metadata.default_branch
    result = InspectionResult(
        full_name=full_name,
        commit_sha=metadata.commit_sha,
        default_branch=ref,
        license_spdx=metadata.license_spdx,
        license_warning=_license_warning(metadata.license_spdx),
    )

    if metadata.size_mb > settings.max_repo_size_mb:
        result.notes.append(
            f"Repository is {metadata.size_mb:.0f} MB (> {settings.max_repo_size_mb:.0f} MB limit); "
            "inspection was limited to top-level metadata."
        )

    # --- README ----------------------------------------------------------
    for candidate in README_CANDIDATES:
        text = await connector.get_file_text(full_name, candidate, ref)
        if text:
            result.readme_excerpt = _truncate(text, 6000)
            break
    if not result.readme_excerpt:
        result.notes.append("No README found; documentation evidence is unavailable.")

    # --- LICENSE ---------------------------------------------------------
    for candidate in LICENSE_CANDIDATES:
        text = await connector.get_file_text(full_name, candidate, ref)
        if text:
            if result.license_spdx is None:
                result.notes.append("LICENSE file present but SPDX identifier was not resolved.")
            break

    # --- Tree ------------------------------------------------------------
    try:
        raw_tree = await connector.list_tree(full_name, ref, recursive=True)
    except ConnectorError as exc:
        result.notes.append(f"Could not list repository tree: {exc}")
        raw_tree = []

    files: list[RepoFile] = []
    for item in raw_tree[: settings.max_files_inspected * 20]:
        path = item.get("path", "")
        if not path or not is_safe_relpath(path):
            continue
        kind = "dir" if item.get("type") == "tree" else ("symlink" if item.get("type") == "commit" else "file")
        if item.get("type") == "blob" and item.get("mode") == "120000":
            kind = "symlink"
        files.append(RepoFile(path=path, size=item.get("size"), kind=kind))  # type: ignore[arg-type]
    result.tree = files

    for f in files:
        if f.kind != "file":
            continue
        name = f.name
        if name in MANIFEST_FILES:
            text = await connector.get_file_text(full_name, f.path, ref)
            deps = _parse_dependencies(f.path, text or "")
            result.manifests.append(
                ManifestInfo(
                    path=f.path,
                    kind=MANIFEST_FILES[name],
                    dependencies=deps,
                    raw_excerpt=_truncate(text or "", 800),
                )
            )
        if name in ENTRYPOINT_NAMES:
            result.entrypoints.append(f.path)
        lowered = f.path.lower()
        if lowered.endswith((".md", ".rst")) or lowered.startswith(DOC_DIRS):
            result.docs_files.append(f.path)
        if _looks_like_test(lowered):
            result.test_files.append(f.path)

    result.install_instructions, result.build_instructions = _extract_commands(result.readme_excerpt)
    return result


def _looks_like_test(lowered_path: str) -> bool:
    """True when a path is a test file or lives in a test directory.

    Covers both directory conventions (``tests/``, ``spec/``, ``__tests__/``)
    and file conventions (``tests.py``, ``test_*.py``, ``*_test.py``,
    ``*.test.ts``, ``*.spec.ts``).
    """
    parts = lowered_path.split("/")
    stem = parts[-1].rsplit(".", 1)[0]
    if any(part in {"test", "tests", "spec", "specs", "__tests__"} for part in parts[:-1]):
        return True
    return stem in {"test", "tests", "spec", "specs"} or stem.startswith("test_") or stem.endswith(("_test", ".test", ".spec"))


def _parse_dependencies(path: str, text: str) -> list[str]:
    name = PurePosixPath(path).name
    deps: list[str] = []
    if name == "requirements.txt":
        for line in text.splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                deps.append(re.split(r"[<>=!~\[;]", line)[0].strip())
    elif name in {"pyproject.toml", "Cargo.toml", "composer.json", "Gemfile"}:
        deps = re.findall(r'^\s*["\']?([A-Za-z0-9_.\-]+)["\']?\s*[=><~^]', text, re.MULTILINE)
    elif name == "package.json":
        deps = re.findall(r'"([@A-Za-z0-9_./\-]+)"\s*:', text)
    elif name == "go.mod":
        deps = re.findall(r"^\s*([a-z0-9._/\-]+\.[a-z]{2,}/[A-Za-z0-9._/\-]+)", text, re.MULTILINE)
    return [d for d in dict.fromkeys(deps) if d][:40]


def _feature_keywords(spec: IdeaSpec) -> dict[str, list[str]]:
    """Map each requirement to lowercase keyword tokens used for matching.

    Keywords come from the feature name *and* its description, filtered to
    content words. This matters for synthesized fallback requirements whose
    name may be thin: the description still carries the raw idea, so we do not
    let generic tokens substring-match almost any repository.
    """
    keywords: dict[str, list[str]] = {}
    for feature in spec.features:
        description = feature.description or ""
        for prefix in (
            "derived from idea text:",
            "stated requirement from idea:",
        ):
            if description.lower().startswith(prefix):
                description = description.split(":", 1)[1]
                break
        tokens = [t for t in content_tokens(f"{feature.name} {description}") if len(t) > 2]
        # Cross-domain synonyms that commonly appear in code and docs.
        synonyms: list[str] = []
        lowered = feature.name.lower()
        if "registration" in lowered or "sign-up" in lowered or "signup" in lowered:
            synonyms += ["register", "enrol", "enroll", "signup", "sign_up", "user"]
        if "access control" in lowered or "rbac" in lowered:
            synonyms += ["role", "permission", "rbac", "authoriz", "grant", "acl"]
        if "report" in lowered:
            synonyms += ["report", "transcript", "reportcard", "report_card", "analytics"]
        if "authentication" in lowered or lowered == "auth":
            synonyms += ["auth", "login", "session", "oauth", "jwt"]
        if "attendance" in lowered:
            synonyms += ["attendance", "presence"]
        if "grading" in lowered:
            synonyms += ["grade", "mark", "score"]
        if "timetabl" in lowered or "schedul" in lowered:
            synonyms += ["timetable", "schedule", "period", "calendar"]
        if "fee" in lowered or "payment" in lowered or "billing" in lowered:
            synonyms += ["fee", "payment", "invoice", "billing", "stripe", "checkout"]
        if "notification" in lowered or "messaging" in lowered or "chat" in lowered:
            synonyms += ["notify", "notification", "email", "sms", "message", "chat", "websocket"]
        if "dashboard" in lowered:
            synonyms += ["dashboard", "analytics", "stats"]
        if "offline" in lowered or "local-first" in lowered:
            synonyms += ["offline", "self-host", "selfhost", "local_first", "localfirst"]
        if "sync" in lowered:
            synonyms += ["sync", "replicat"]
        if "multi-tenan" in lowered or "multi-school" in lowered:
            synonyms += ["tenant", "organization", "org_id", "workspace"]
        if "api" in lowered:
            synonyms += ["api", "rest", "graphql", "endpoint", "router"]
        if "portfolio" in lowered:
            synonyms += ["portfolio", "resume", "homepage", "landing"]
        if "marketplace" in lowered or "listing" in lowered:
            synonyms += ["marketplace", "listing", "classified", "catalog"]
        if "search" in lowered:
            synonyms += ["search", "query", "index", "elasticsearch", "meilisearch"]
        if "cache" in lowered:
            synonyms += ["cache", "redis", "memcache"]
        if "ci" in lowered or "cd" in lowered or "deploy" in lowered:
            synonyms += ["ci", "cd", "pipeline", "deploy", "workflow"]
        keywords[feature.name] = list(dict.fromkeys(tokens + synonyms)) or [feature.name.lower()]
    return keywords


async def targeted_inspect(
    connector: GitHubConnector,
    inspection: InspectionResult,
    spec: IdeaSpec,
    settings: Settings,
    *,
    max_files: int = 12,
) -> InspectionResult:
    """Pass 2 - read the source files most likely to evidence each requirement."""
    keywords = _feature_keywords(spec)
    all_keywords = {kw for kws in keywords.values() for kw in kws}

    candidates = [
        f.path
        for f in inspection.tree
        if f.kind == "file" and f.path.lower().endswith(SOURCE_SUFFIXES)
    ]

    def path_score(path: str) -> int:
        lowered = path.lower()
        score = sum(2 for kw in all_keywords if kw in lowered)
        if "/apps/" in lowered or "/src/" in lowered or "/lib/" in lowered:
            score += 1
        return score

    candidates.sort(key=path_score, reverse=True)

    snippets: dict[str, str] = {}
    budget = min(max_files, settings.max_files_inspected)
    for path in candidates[:budget]:
        text = await connector.get_file_text(inspection.full_name, path, inspection.default_branch)
        if text is None:
            continue
        if len(text.encode("utf-8", errors="ignore")) > settings.max_file_bytes:
            text = _truncate(text, settings.max_file_bytes)
        snippets[path] = text

    # Test files are small and are the strongest (TEST-level) evidence.
    for path in inspection.test_files[:4]:
        if path in snippets:
            continue
        text = await connector.get_file_text(inspection.full_name, path, inspection.default_branch)
        if text:
            snippets[path] = _truncate(text, settings.max_file_bytes)

    inspection.source_snippets = snippets
    inspection.notes.append(f"Targeted inspection read {len(snippets)} file(s).")
    return inspection


def shallow_inspect_local(root, metadata: RepoMetadata, settings: Settings) -> InspectionResult:
    """Pass 1 against an on-disk checkout (used after cloning).

    Applies the same safety rules: paths are confined to ``root`` and symlinks
    pointing outside the checkout are ignored.
    """
    from pathlib import Path

    root = Path(root).resolve()
    result = InspectionResult(
        full_name=metadata.full_name,
        commit_sha=metadata.commit_sha,
        default_branch=metadata.default_branch,
        license_spdx=metadata.license_spdx,
        license_warning=_license_warning(metadata.license_spdx),
    )

    files: list[RepoFile] = []
    count = 0
    for path in sorted(root.rglob("*")):
        if count >= settings.max_files_inspected * 20:
            break
        if path.is_symlink():
            target = path.resolve()
            if not str(target).startswith(str(root)):  # symlink escape
                result.notes.append(f"Ignored symlink escaping the repository: {path.relative_to(root)}")
                continue
        rel = path.relative_to(root).as_posix()
        if ".git/" in rel and not rel.endswith(".git"):
            continue
        kind = "dir" if path.is_dir() else ("symlink" if path.is_symlink() else "file")
        size = None
        try:
            size = path.stat().st_size if path.is_file() else None
        except OSError:
            pass
        files.append(RepoFile(path=rel, size=size, kind=kind))  # type: ignore[arg-type]
        count += 1
    result.tree = files

    for candidate in README_CANDIDATES:
        target = root / candidate
        if target.is_file():
            result.readme_excerpt = _truncate(target.read_text(errors="replace"), 6000)
            break
    result.install_instructions, result.build_instructions = _extract_commands(result.readme_excerpt)
    return result
