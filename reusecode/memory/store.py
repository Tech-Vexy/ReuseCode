"""Memory & persistence: local JSON records with commit-SHA keyed caching.

Design rules:

* Everything is plain JSON on the filesystem - no database, per the MVP scope.
* Repository inspection results are cached by ``(full_name, commit_sha)`` so a
  re-run against the same commit is free, and stale caches are never mixed.
* A defensive guard rejects any payload that looks like it contains a
  credential, enforcing the "keep the GitHub credential outside the Sprite"
  requirement at the persistence boundary.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from ..config import WorkspacePaths
from ..schemas import (
    DiscoveryResult,
    IdeaSpec,
    InspectionResult,
    RepoEvaluation,
    RepoMetadata,
    ReusePlan,
    RunMetrics,
)

__all__ = ["MemoryStore", "slugify", "SecretLeakError"]

_SECRET_HINTS = ("token", "authorization", "password", "secret", "apikey", "api_key", "credential")


class SecretLeakError(RuntimeError):
    """Raised when a payload that looks like it contains a secret is persisted."""


def slugify(text: str, max_length: int = 60) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (slug or "item")[:max_length]


def _dump(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json")


def _guard_no_secrets(payload: Any, _path: str = "$") -> None:
    if isinstance(payload, dict):
        for key, value in payload.items():
            if any(hint in str(key).lower() for hint in _SECRET_HINTS) and value:
                # `license`/`license_spdx` etc. are fine; only flag credential-ish keys.
                if str(key).lower() in {"license", "license_spdx", "license_warning"}:
                    continue
                raise SecretLeakError(f"refusing to persist potential secret at {_path}.{key}")
            _guard_no_secrets(value, f"{_path}.{key}")
    elif isinstance(payload, list):
        for index, item in enumerate(payload):
            _guard_no_secrets(item, f"{_path}[{index}]")


class MemoryStore:
    """Filesystem-backed research memory."""

    def __init__(self, paths: WorkspacePaths | None = None) -> None:
        self.paths = paths or WorkspacePaths()
        self.paths.ensure()

    # -- low level ---------------------------------------------------------
    def _write_json(self, path: Path, payload: Any) -> Path:
        _guard_no_secrets(payload)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return path

    def _read_json(self, path: Path) -> dict[str, Any] | None:
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    # -- ideas -------------------------------------------------------------
    def save_idea(self, spec: IdeaSpec) -> Path:
        payload = _dump(spec) | {"saved_at": datetime.now(UTC).isoformat()}
        return self._write_json(self.paths.ideas_dir / f"{slugify(spec.title)}.json", payload)

    def list_ideas(self) -> list[dict[str, Any]]:
        return [item for p in sorted(self.paths.ideas_dir.glob("*.json")) if (item := self._read_json(p))]

    # -- discovery ---------------------------------------------------------
    def save_discovery(self, result: DiscoveryResult) -> Path:
        return self._write_json(self.paths.analysis_dir / "candidates.json", _dump(result))

    def save_requirements(self, spec: IdeaSpec) -> Path:
        return self._write_json(self.paths.analysis_dir / "requirements.json", _dump(spec))

    # -- repository cache --------------------------------------------------
    def _repo_cache_path(self, full_name: str, sha: str | None) -> Path:
        key = f"{slugify(full_name)}__{(sha or 'unknown')[:12]}.json"
        return self.paths.repositories_dir / key

    def save_repository_snapshot(
        self, metadata: RepoMetadata, inspection: InspectionResult | None = None
    ) -> Path:
        payload = {"metadata": _dump(metadata)}
        if inspection is not None:
            payload["inspection"] = _dump(inspection)
        return self._write_json(self._repo_cache_path(metadata.full_name, metadata.commit_sha), payload)

    def load_repository_snapshot(self, full_name: str, sha: str | None) -> dict[str, Any] | None:
        return self._read_json(self._repo_cache_path(full_name, sha))

    def repository_index(self) -> list[dict[str, Any]]:
        """Commit-SHA tracking table across cached repositories."""
        index: list[dict[str, Any]] = []
        for path in sorted(self.paths.repositories_dir.glob("*.json")):
            payload = self._read_json(path)
            if not payload:
                continue
            meta = payload.get("metadata", {})
            index.append(
                {
                    "full_name": meta.get("full_name", path.stem),
                    "commit_sha": meta.get("commit_sha"),
                    "pushed_at": meta.get("pushed_at"),
                    "license_spdx": meta.get("license_spdx"),
                    "cached_at": datetime.fromtimestamp(path.stat().st_mtime, tz=UTC).isoformat(),
                }
            )
        return index

    # -- evaluations -------------------------------------------------------
    def save_evaluation(self, evaluation: RepoEvaluation) -> Path:
        key = f"{slugify(evaluation.full_name)}__{(evaluation.commit_sha or 'unknown')[:12]}.json"
        return self._write_json(self.paths.evaluations_dir / key, _dump(evaluation))

    def save_plan(self, plan: ReusePlan) -> Path:
        return self._write_json(self.paths.analysis_dir / "reuse_plan.json", _dump(plan))

    # -- metrics -----------------------------------------------------------
    def record_metrics(self, metrics: RunMetrics) -> Path:
        name = f"{slugify(metrics.idea_title)}__{metrics.mode}.json"
        return self._write_json(self.paths.memory_dir / "metrics" / name, _dump(metrics))

    def list_metrics(self) -> list[dict[str, Any]]:
        return [
            item
            for p in sorted((self.paths.memory_dir / "metrics").glob("*.json"))
            if (item := self._read_json(p))
        ]

    # -- long-term notes (agent-written memories) ---------------------------
    def append_note(self, text: str) -> Path:
        """Append a free-text memory note (JSONL) that survives across runs."""
        record = {"ts": datetime.now(UTC).isoformat(), "text": text}
        _guard_no_secrets(record)
        path = self.paths.memory_dir / "notes.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        return path

    def recent_notes(self, limit: int = 30) -> list[dict[str, Any]]:
        path = self.paths.memory_dir / "notes.jsonl"
        if not path.exists():
            return []
        lines = path.read_text(encoding="utf-8").splitlines()
        notes: list[dict[str, Any]] = []
        for line in lines[-limit:]:
            try:
                notes.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return notes

    # -- chat transcripts ---------------------------------------------------
    def _chat_path(self, session_id: str) -> Path:
        return self.paths.chats_dir / f"{slugify(session_id, 80)}.jsonl"

    def save_chat_turn(self, session_id: str, role: str, content: str) -> Path:
        """Append one chat turn to the session's persistent transcript."""
        record = {
            "ts": datetime.now(UTC).isoformat(),
            "role": role,
            "content": content[:20_000],
        }
        _guard_no_secrets(record)
        path = self._chat_path(session_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        return path

    def chat_history(self, session_id: str, limit: int = 50) -> list[dict[str, Any]]:
        path = self._chat_path(session_id)
        if not path.exists():
            return []
        turns: list[dict[str, Any]] = []
        for line in path.read_text(encoding="utf-8").splitlines()[-limit:]:
            try:
                turns.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return turns

    # -- full message history (pydantic-ai JSON, stored opaquely) ------------
    def _history_path(self, session_id: str) -> Path:
        return self.paths.chats_dir / f"{slugify(session_id, 80)}.messages.json"

    def save_message_history(self, session_id: str, raw: str) -> Path:
        """Persist the raw pydantic-ai message-history JSON for a session."""
        path = self._history_path(session_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(raw, encoding="utf-8")
        return path

    def load_message_history(self, session_id: str) -> str | None:
        path = self._history_path(session_id)
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        return raw or None

    def recall_context(self, limit: int = 30) -> dict[str, Any]:
        """Compact digest of everything the agent should remember."""
        ideas = [
            {"title": i.get("title"), "saved_at": i.get("saved_at")}
            for i in self.list_ideas()[-10:]
            if isinstance(i, dict)
        ]
        return {
            "notes": self.recent_notes(limit),
            "recent_ideas": ideas,
        }
