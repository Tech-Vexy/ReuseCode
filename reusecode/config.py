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
    def chats_dir(self) -> Path:
        return self.memory_dir / "chats"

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
            self.chats_dir,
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

    # --- Bitbucket connector ----------------------------------------------
    # Base URL of the Sprites Bitbucket Connector gateway (should point at the
    # proxied /2.0 API root). When the connector is configured, Bitbucket
    # requests are proxied through this gateway; the gateway holds the
    # credential, so `bitbucket_token` may legitimately be empty.
    bitbucket_gateway_url: str = Field(
        default_factory=lambda: os.environ.get("REUSECODE_BITBUCKET_GATEWAY_URL", "").strip()
    )
    # Optional Bitbucket access token, used only for direct api.bitbucket.org
    # calls (local development). Never persisted.
    bitbucket_token: str | None = Field(
        default_factory=lambda: os.environ.get("REUSECODE_BITBUCKET_TOKEN") or None
    )
    bitbucket_api_base: str = Field(
        default_factory=lambda: os.environ.get("REUSECODE_BITBUCKET_API_BASE", "https://api.bitbucket.org/2.0")
    )
    # Comma-separated Bitbucket workspace slugs to scope repository search to
    # ("reuse internal code first"). Bitbucket has no global public-repo
    # search, so workspace scoping is the supported discovery path; public
    # discovery goes through web search instead.
    bitbucket_workspaces: str = Field(
        default_factory=lambda: os.environ.get("REUSECODE_BITBUCKET_WORKSPACES", "").strip()
    )

    # --- MCP server ---------------------------------------------------------
    # Shared bearer token for `reusecode mcp --transport http`. The server
    # refuses to start without it; clients present it as
    # ``X-ReuseCode-Token`` (or ``Authorization: Bearer``). The Fly web app's
    # /mcp pass-through injects it server-side so the Sprite URL token and
    # this token never collide on the Authorization header.
    mcp_token: str | None = Field(
        default_factory=lambda: os.environ.get("REUSECODE_MCP_TOKEN") or None
    )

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
    # Any pydantic-ai model string. The default targets NVIDIA NIM through its
    # OpenAI-compatible endpoint; override REUSECODE_MODEL for another model
    # (e.g. "openai:gpt-4o", "anthropic:claude-...").
    model_name: str = Field(
        default_factory=lambda: os.environ.get("REUSECODE_MODEL", "nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b")
    )
    # OpenAI-compatible chat endpoint used for "nvidia:"/unprefixed model
    # specs. Defaults to NVIDIA NIM. "openai:"-prefixed specs always use
    # pydantic-ai's native OpenAI provider instead.
    llm_base_url: str = Field(
        default_factory=lambda: os.environ.get(
            "REUSECODE_LLM_BASE_URL", "https://integrate.api.nvidia.com/v1"
        ).strip()
    )
    # API key for ``llm_base_url``. Accepts NVIDIA_API_KEY (nvapi-...),
    # REUSECODE_LLM_API_KEY or OPENAI_API_KEY. Never persisted or logged.
    llm_api_key: str | None = Field(
        default_factory=lambda: (
            os.environ.get("REUSECODE_LLM_API_KEY")
            or os.environ.get("NVIDIA_API_KEY")
            or os.environ.get("OPENAI_API_KEY")
            or None
        )
    )
    # Model for the conversational Pydantic AI agent. Empty = ``model_name``.
    # Accepts any pydantic-ai model string.
    agent_model: str = Field(default_factory=lambda: os.environ.get("REUSECODE_AGENT_MODEL", "").strip())
    # Usage caps for one conversational agent turn (0 = unlimited).
    agent_request_limit: int = Field(default_factory=lambda: _env_int("REUSECODE_AGENT_REQUEST_LIMIT", 30))
    agent_tool_call_limit: int = Field(default_factory=lambda: _env_int("REUSECODE_AGENT_TOOL_CALL_LIMIT", 40))
    # Retries for malformed tool calls (bad/missing args). Pydantic AI's
    # default of 1 aborts the whole run when a weak model emits a bad call
    # twice; 3 gives it room to self-correct.
    agent_tool_retries: int = Field(default_factory=lambda: _env_int("REUSECODE_AGENT_TOOL_RETRIES", 3))
    # Fallback model spec: when the agent model raises UnexpectedModelBehavior
    # (e.g. a model that persistently emits malformed tool calls), the turn is
    # retried once on this model. Same spec syntax as REUSECODE_AGENT_MODEL;
    # empty string disables the fallback.
    agent_fallback_model: str = Field(
        default_factory=lambda: os.environ.get(
            "REUSECODE_AGENT_FALLBACK_MODEL", "nvidia:z-ai/glm-5.3-flash"
        ).strip()
    )
    # Context-window management for the conversational agent: maximum number of
    # history messages kept, and a character budget; oldest request/response
    # pairs are dropped first when either limit is exceeded.
    history_max_messages: int = Field(default_factory=lambda: _env_int("REUSECODE_HISTORY_MAX_MESSAGES", 80))
    history_max_chars: int = Field(default_factory=lambda: _env_int("REUSECODE_HISTORY_MAX_CHARS", 300_000))

    # --- Coding-agent capabilities (pydantic-ai-harness) ---------------------
    # Give the Sprite a desktop (X11) so the ComputerUse capability can see
    # and control the screen. Off by default: a desktop costs extra resources.
    computer_use: bool = Field(default_factory=lambda: _env_bool("REUSECODE_COMPUTER_USE", False))
    # Comma-separated harness capabilities enabled on the coding agent.
    # Supported: current_time, detect_loops, report_tool_errors,
    # tool_output_limits, planning. "none"/"" disables all.
    agent_capabilities: str = Field(
        default_factory=lambda: os.environ.get(
            "REUSECODE_AGENT_CAPABILITIES",
            "current_time,detect_loops,report_tool_errors,tool_output_limits",
        ).strip()
    )
    # Register the ReuseCode research tools (discovery/evaluation) on the
    # coding agent so it can research before writing code.
    code_agent_research_tools: bool = Field(
        default_factory=lambda: _env_bool("REUSECODE_CODE_AGENT_RESEARCH_TOOLS", True)
    )

    # --- MCP tool servers --------------------------------------------------
    # JSON-encoded list of MCP server specs passed directly to the harness
    # McpServers capability. Each entry is a dict accepted by McpServers, e.g.:
    #   '[{"type":"stdio","cmd":"uvx","args":["mcp-server-brave-search"]}]'
    # When empty or absent, no MCP servers are loaded.
    mcp_servers: str = Field(
        default_factory=lambda: os.environ.get("REUSECODE_MCP_SERVERS", "").strip()
    )

    # --- Web search --------------------------------------------------------
    # Provider for the built-in web_search agent tool.
    # Supported: "auto" (default), "brave", "tavily", "tavily_gateway".
    # "auto" prefers the Sprites Tavily connector gateway — keyless inside a
    # Sprite — then falls back to keyed Tavily/Brave. Set to "" to disable.
    web_search_provider: str = Field(
        default_factory=lambda: os.environ.get(
            "REUSECODE_WEB_SEARCH_PROVIDER", "auto"
        ).strip().lower()
    )
    # API key for the web search provider. Accepts BRAVE_API_KEY,
    # TAVILY_API_KEY, or the generic REUSECODE_WEB_SEARCH_API_KEY. Not needed
    # when the Sprites Tavily connector is granted to the Sprite.
    web_search_api_key: str | None = Field(
        default_factory=lambda: (
            os.environ.get("REUSECODE_WEB_SEARCH_API_KEY")
            or os.environ.get("BRAVE_API_KEY")
            or os.environ.get("TAVILY_API_KEY")
            or None
        )
    )
    # Sprites Tavily connector gateway URL for web search inside a Sprite.
    # Accepts REUSECODE_TAVILY_GATEWAY_URL; when empty, the gateway is
    # auto-discovered via /v1/gateway/list (Sprite request signature only).
    tavily_gateway_url: str = Field(
        default_factory=lambda: os.environ.get("REUSECODE_TAVILY_GATEWAY_URL", "").strip()
    )

    # --- Model routing -------------------------------------------------------
    # Set to "0" to disable task-aware routing and use a single model.
    model_routing: bool = Field(
        default_factory=lambda: _env_bool("REUSECODE_MODEL_ROUTING", True)
    )
    # Per-task model overrides: REUSECODE_MODEL_<TASK> env vars are read
    # directly by the router (see reusecode/model_router.py). The settings
    # object documents the keys here for discoverability.
    # e.g. REUSECODE_MODEL_CODING=kimi-k3.1-pro
    #      REUSECODE_MODEL_FAST=glm-5.3-flash
    #      REUSECODE_MODEL_REASONING=mistral-large-4-1t-a52b
    #      REUSECODE_MODEL_RESEARCH=nemotron-3.5-super-vl-120b-a12b
    #      REUSECODE_MODEL_VISION=nemotron-3.5-super-vl-120b-a12b
    #      REUSECODE_MODEL_LONG_CONTEXT=kimi-k3.1-pro
    #      REUSECODE_MODEL_SMALL_CODING=nemotron-3.5-bolt-e4b
    #      REUSECODE_MODEL_FLASH=minimax-m3.1-flash
    #      REUSECODE_MODEL_LIGHTWEIGHT=nemotron-3.5-lightning-30b-a3b
    #      REUSECODE_MODEL_THINKING=inkling-2-small

    # --- Fly.io Machines preview -------------------------------------------
    # Master switch for the preview_deploy/preview_destroy agent tools.
    # Credentials resolve lazily on first use (see FlyMachinesClient):
    # REUSECODE_FLY_GATEWAY_URL → FLY_API_TOKEN/REUSECODE_FLY_API_TOKEN →
    # Sprites Fly-connector auto-discovery inside a Sprite.
    fly_preview_enabled: bool = Field(
        default_factory=lambda: _env_bool("REUSECODE_FLY_PREVIEW", True)
    )
    # Sprites Fly.io connector gateway URL. When empty and no API token is
    # set, the gateway is auto-discovered via /v1/gateway/list (works only
    # inside a Sprite — no access token needs to be configured there).
    fly_gateway_url: str = Field(
        default_factory=lambda: os.environ.get("REUSECODE_FLY_GATEWAY_URL", "").strip()
    )
    # API token for the Fly.io Machines API (api.machines.dev). Accepts
    # FLY_API_TOKEN or REUSECODE_FLY_API_TOKEN — only needed outside a Sprite
    # or when the Fly.io connector is not granted.
    fly_api_token: str | None = Field(
        default_factory=lambda: (
            os.environ.get("REUSECODE_FLY_API_TOKEN")
            or os.environ.get("FLY_API_TOKEN")
            or None
        )
    )
    # Direct Machines API base override (mainly for testing/proxies).
    fly_machines_api_base: str = Field(
        default_factory=lambda: os.environ.get(
            "REUSECODE_FLY_API_BASE", "https://api.machines.dev/v1"
        ).strip()
    )
    # Fly.io app name that owns the preview Machines. Must already exist
    # (created once with `fly apps create`). Defaults to the main app name.
    fly_app_name: str = Field(
        default_factory=lambda: os.environ.get("REUSECODE_FLY_APP_NAME", "reusecode-preview")
    )
    # Fly.io org slug for Machine operations (e.g. "personal").
    fly_org_slug: str = Field(
        default_factory=lambda: os.environ.get("REUSECODE_FLY_ORG_SLUG", "personal")
    )
    # Fly region to place preview Machines in.
    fly_preview_region: str = Field(
        default_factory=lambda: os.environ.get("REUSECODE_FLY_PREVIEW_REGION", "iad")
    )
    # Docker image used for preview Machines. Must expose a web server on
    # port 8080. Defaults to a minimal Python image that the agent populates.
    fly_preview_image: str = Field(
        default_factory=lambda: os.environ.get(
            "REUSECODE_FLY_PREVIEW_IMAGE", "ghcr.io/superfly/flyio-preview:latest"
        )
    )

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
    # Snapshot the Sprite filesystem before an implementing run so a failed
    # agent experiment can be rewound with `reusecode sprite checkpoint restore`.
    sprite_checkpoint: bool = Field(
        default_factory=lambda: os.environ.get("REUSECODE_SPRITE_CHECKPOINT", "1") not in {"0", "false", "no"}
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
        secret_fields = {
            "github_token",
            "bitbucket_token",
            "mcp_token",
            "sprite_token",
            "llm_api_key",
            "fly_api_token",
            "web_search_api_key",
        }
        return self.model_dump(mode="json", exclude=secret_fields) | {
            name: "<redacted>" if getattr(self, name) else None for name in secret_fields
        }

    @classmethod
    def from_env(cls) -> Settings:
        return cls()
