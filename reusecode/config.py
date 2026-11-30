"""Runtime configuration for ReuseCode.

Configuration is read from environment variables so that a Fly.io Sprite can be
configured without baking secrets into the image. GitHub credentials are read
from the environment and are *never* written to disk by any code path in this
package (see :meth:`Settings.redacted` and the memory store).
"""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, Field

__all__ = ["Settings", "WorkspacePaths"]


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return int(raw)


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return float(raw)


def default_root() -> Path:
    """Prefer the documented ``/work`` location, falling back to the CWD.

    Inside a Fly Sprite ``/work`` exists and is writable. In other environments
    (local development, CI) we fall back to ``./work`` so nothing needs sudo.
    """
    env = os.environ.get("REUSECODE_ROOT")
    if env:
        return Path(env)
    work = Path("/work")
    try:
        if work.exists():
            return work
        work.mkdir()
        return work
    except OSError:
        return Path.cwd() / "work"


class WorkspacePaths(BaseModel):
    """Filesystem layout used by the agent (mirrors the documented /work tree)."""

    root: Path = Field(default_factory=default_root)
    package: Path | None = None

    @property
    def analysis_dir(self) -> Path:
        return self.root / "analysis"

    @property
    def evaluations_dir(self) -> Path:
        return self.analysis_dir / "evaluations"

    @property
    def candidates_dir(self) -> Path:
        return self.analysis_dir / "candidates"

    @property
    def memory_dir(self) -> Path:
        return self.root / "memory"

    @property
    def ideas_dir(self) -> Path:
        return self.memory_dir / "ideas"

    @property
    def repositories_dir(self) -> Path:
        return self.memory_dir / "repositories"

    @property
    def project_dir(self) -> Path:
        return self.root / "project"

    @property
    def clone_dir(self) -> Path:
        return self.project_dir / "selected-foundation"

    @property
    def reuse_plan_path(self) -> Path:
        return self.root / "REUSE_PLAN.md"

    def ensure(self) -> None:
        """Create every directory the agent writes to."""
        for path in (
            self.analysis_dir,
            self.evaluations_dir,
            self.candidates_dir,
            self.memory_dir,
            self.ideas_dir,
            self.repositories_dir,
            self.project_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


class Settings(BaseModel):
    """Configuration for a single ReuseCode run."""

    # --- Connector ---------------------------------------------------------
    # Base URL of the Sprites GitHub Connector gateway. When the connector is
    # configured, requests are proxied through this gateway; the gateway holds
    # the credential, so `github_token` may legitimately be empty.
    github_gateway_url: str = Field(
        default_factory=lambda: os.environ.get("REUSECODE_GITHUB_GATEWAY_URL", "").strip()
    )
    # Optional token, used only for direct api.github.com calls (e.g. local
    # development, or public rate-limit headroom). Never persisted.
    github_token: str | None = Field(
        default_factory=lambda: os.environ.get("REUSECODE_GITHUB_TOKEN") or None
    )
    github_api_base: str = Field(
        default_factory=lambda: os.environ.get("REUSECODE_GITHUB_API_BASE", "https://api.github.com")
    )
    git_user_agent: str = "reusecode/0.1"

    # --- Networking --------------------------------------------------------
    request_timeout: float = Field(default_factory=lambda: _env_float("REUSECODE_REQUEST_TIMEOUT", 20.0))
    max_retries: int = Field(default_factory=lambda: _env_int("REUSECODE_MAX_RETRIES", 3))
    backoff_base: float = Field(default_factory=lambda: _env_float("REUSECODE_BACKOFF_BASE", 0.5))

    # --- Discovery limits (cost control) -----------------------------------
    search_queries: int = Field(default_factory=lambda: _env_int("REUSECODE_SEARCH_QUERIES", 4))
    search_results_per_query: int = Field(default_factory=lambda: _env_int("REUSECODE_RESULTS_PER_QUERY", 8))
    shortlist_size: int = Field(default_factory=lambda: _env_int("REUSECODE_SHORTLIST_SIZE", 5))
    deep_inspection_size: int = Field(default_factory=lambda: _env_int("REUSECODE_DEEP_INSPECTION", 3))

    # --- Inspection limits -------------------------------------------------
    max_repo_size_mb: float = Field(default_factory=lambda: _env_float("REUSECODE_MAX_REPO_MB", 250.0))
    max_files_inspected: int = Field(default_factory=lambda: _env_int("REUSECODE_MAX_FILES", 60))
    max_file_bytes: int = Field(default_factory=lambda: _env_int("REUSECODE_MAX_FILE_BYTES", 200_000))

    # --- Execution safety --------------------------------------------------
    command_timeout: float = Field(default_factory=lambda: _env_float("REUSECODE_COMMAND_TIMEOUT", 180.0))
    clone_depth: int = Field(default_factory=lambda: _env_int("REUSECODE_CLONE_DEPTH", 1))

    # --- Model / agent -----------------------------------------------------
    model_name: str = Field(default_factory=lambda: os.environ.get("REUSECODE_MODEL", "google:gemini-3.8-flash"))
    # Model for the conversational Pydantic AI agent. Empty = ``model_name``.
    # Accepts any pydantic-ai model string.
    agent_model: str = Field(default_factory=lambda: os.environ.get("REUSECODE_AGENT_MODEL", "").strip())

    # --- Fly.io Sprites -----------------------------------------------------
    # Token for the Sprites control-plane API (api.sprites.dev). Accepts
    # SPRITE_TOKEN, SPRITES_TOKEN, SPRITES_API_TOKEN or SPRITE_API_TOKEN. Only needed on the
    # *controller* side that provisions Sprites; inside a Sprite the GitHub
    # connector gateway authenticates by request signature instead.
    sprite_token: str | None = Field(
        default_factory=lambda: (
            os.environ.get("SPRITE_TOKEN")
            or os.environ.get("SPRITES_TOKEN")
            or os.environ.get("SPRITES_API_TOKEN")
            or os.environ.get("SPRITE_API_TOKEN")
            or None
        )
    )
    sprites_api_base: str = Field(
        default_factory=lambda: os.environ.get("REUSECODE_SPRITES_API_BASE", "https://api.sprites.dev")
    )
    sprite_name: str = Field(
        default_factory=lambda: os.environ.get("REUSECODE_SPRITE_NAME", "reusecode")
    )
    # Remote directory inside the Sprite that receives the pushed source tree.
    sprite_remote_dir: str = Field(
        default_factory=lambda: os.environ.get("REUSECODE_SPRITE_REMOTE_DIR", "/work/reusecode")
    )
    # Working directory for the harness-backed agent (SpritesSandbox + Coder).
    # Sprites run commands as the non-root ``sprite`` user, whose home is
    # ``/home/sprite``, so it defaults there rather than to ``/work``.
    harness_working_dir: str = Field(
        default_factory=lambda: os.environ.get("REUSECODE_HARNESS_WORKING_DIR", "/home/sprite/reusecode")
    )

    # --- Gemini Sprites Connector (optional model gateway) -------------------
    # When set, the agent inside the Sprite calls Gemini through the Connector
    # gateway instead of directly to generativelanguage.googleapis.com.
    # The gateway holds the Google API key; the Sprite itself never sees it.
    # Set via REUSECODE_GEMINI_GATEWAY_URL, or auto-discovered from
    # /v1/gateway/list when running inside a Sprite.
    gemini_gateway_url: str = Field(
        default_factory=lambda: os.environ.get("REUSECODE_GEMINI_GATEWAY_URL", "").strip()
    )

    # --- Pinecone vector memory (optional Sprites Connector) ------------------
    # Base URL of the Sprites Pinecone Connector gateway. When unset, discovery
    # via /v1/gateway/list is attempted (works only inside a Sprite). When no
    # connector is available the vector stage is skipped entirely.
    pinecone_gateway_url: str = Field(
        default_factory=lambda: os.environ.get("REUSECODE_PINECONE_GATEWAY_URL", "").strip()
    )
    # Pinecone index that stores codebase evidence embeddings across runs.
    vector_index: str = Field(
        default_factory=lambda: os.environ.get("REUSECODE_VECTOR_INDEX", "reusecode-evidence")
    )
    # Hosted embedding model used through the Pinecone Inference API.
    embedding_model: str = Field(
        default_factory=lambda: os.environ.get("REUSECODE_EMBEDDING_MODEL", "llama-text-embed-v2")
    )
    # Master switch for the vector-memory stage (record + rerank).
    vectors_enabled: bool = Field(default_factory=lambda: _env_bool("REUSECODE_VECTORS", True))
    # Max previously-indexed repositories recalled semantically per run.
    vector_recall_size: int = Field(default_factory=lambda: _env_int("REUSECODE_VECTOR_RECALL", 2))
    # Vector backend selector: "auto" (default) and "pinecone" use the Pinecone
    # connector; "off" disables the vector stage entirely.
    vector_backend: str = Field(
        default_factory=lambda: os.environ.get("REUSECODE_VECTOR_BACKEND", "auto").strip().lower()
    )

    # --- Modes -------------------------------------------------------------
    # Offline mode uses bundled fixtures instead of the network. Useful for
    # tests, demos without connectivity, and CI.
    offline: bool = Field(default_factory=lambda: _env_bool("REUSECODE_OFFLINE", False))

    def redacted(self) -> dict:
        """Return a loggable view of the settings with secrets removed."""
        return self.model_dump(mode="json", exclude={"github_token", "sprite_token"}) | {
            "github_token": "<redacted>" if self.github_token else None,
            "sprite_token": "<redacted>" if self.sprite_token else None,
        }

    @classmethod
    def from_env(cls) -> Settings:
        return cls()
