"""Task-aware model routing for NVIDIA NIM models.

The router maps a declared task type to the most appropriate model from the
curated NIM roster.  Every model supports tool calling and long context;
the distinctions are speed, reasoning depth, vision capability, and cost.

Roster
------
All models are accessed through the NVIDIA NIM OpenAI-compatible endpoint
(``https://integrate.api.nvidia.com/v1``) with the same API key.  The
``nvidia:`` prefix is stripped before passing the name to the OpenAI client.

Task types
----------
+-------------------+-------------------------------------------------------+
| TaskType          | Routed to                                             |
+-------------------+-------------------------------------------------------+
| FAST              | glm-5.3-flash — lowest latency, quick answers         |
| CODING            | kimi-k3.1-pro — agentic coding, 1M context            |
| REASONING         | mistral-large-4-1t-a52b — deep logical reasoning      |
| RESEARCH          | nemotron-3.5-super-vl-120b-a12b — flagship default    |
| VISION            | nemotron-3.5-super-vl-120b-a12b — vision+language     |
| LONG_CONTEXT      | kimi-k3.1-pro — 1 M token context window              |
| SMALL_CODING      | nemotron-3.5-bolt-e4b — compact, efficient coding     |
| FLASH             | minimax-m3.1-flash — fast multimodal flash            |
| LIGHTWEIGHT       | nemotron-3.5-lightning-30b-a3b — 30B efficient model  |
| THINKING          | inkling-2-small — small thinking/reasoning model      |
+-------------------+-------------------------------------------------------+

The router is a pure function: ``route_model(task)`` returns a :class:`NimModel`.
Call ``build_nim_model(model, settings)`` to get a live pydantic-ai model object.

Environment overrides
---------------------
Set ``REUSECODE_MODEL_<TASK>`` (e.g. ``REUSECODE_MODEL_CODING``) to override
the default model for any task type.  ``REUSECODE_MODEL_ROUTING=0`` disables
routing and falls back to the default model from ``REUSECODE_MODEL``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .config import Settings

__all__ = [
    "TaskType",
    "NimModel",
    "ROSTER",
    "route_model",
    "build_nim_model",
    "routing_enabled",
]

# ---------------------------------------------------------------------------
# Task taxonomy
# ---------------------------------------------------------------------------

class TaskType(StrEnum):
    """High-level task categories the agent can declare."""

    FAST = "fast"               # Quick lookups, short Q&A, status checks
    CODING = "coding"           # Code generation, debugging, refactoring
    REASONING = "reasoning"     # Multi-step logic, math, analysis
    RESEARCH = "research"       # Open-ended discovery, summarisation
    VISION = "vision"           # Image understanding, screenshots
    LONG_CONTEXT = "long_context"   # Tasks exceeding ~32k tokens
    SMALL_CODING = "small_coding"   # Lightweight coding on constrained budgets
    FLASH = "flash"             # Multimodal flash tasks
    LIGHTWEIGHT = "lightweight" # General tasks on a compact model
    THINKING = "thinking"       # Small thinking / chain-of-thought model

# ---------------------------------------------------------------------------
# Model descriptor
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class NimModel:
    """Descriptor for a single NIM model entry."""

    # Short identifier used in env-var overrides and the select_model tool
    # (e.g. ``"glm-5.3-flash"``).
    id: str
    # Full NIM model path as passed to the OpenAI client.
    nim_name: str
    # Human-readable label for display / tool descriptions.
    label: str
    # Task types this model is the primary choice for.
    primary_tasks: tuple[TaskType, ...] = field(default_factory=tuple)
    # Approximate context window in tokens.
    context_tokens: int = 128_000
    # Whether the model supports image inputs.
    vision: bool = False

    @property
    def nim_spec(self) -> str:
        """pydantic-ai model spec string (``nvidia:<nim_name>``)."""
        return f"nvidia:{self.nim_name}"


# ---------------------------------------------------------------------------
# Curated NIM roster
# ---------------------------------------------------------------------------

ROSTER: tuple[NimModel, ...] = (
    NimModel(
        id="glm-5.3-flash",
        nim_name="z-ai/glm-5.3-flash",
        label="GLM-5.3 Flash (Z.AI) — ultra-low latency",
        primary_tasks=(TaskType.FAST,),
        context_tokens=128_000,
    ),
    NimModel(
        id="kimi-k3.1-pro",
        nim_name="moonshotai/kimi-k3.1-pro",
        label="Kimi K3.1 Pro (Moonshot) — agentic coding, 1M context",
        primary_tasks=(TaskType.CODING, TaskType.LONG_CONTEXT),
        context_tokens=1_000_000,
    ),
    NimModel(
        id="inkling-2-small",
        nim_name="thinkingmachines/inkling-2-small",
        label="Inkling-2 Small (Thinking Machines) — compact reasoning",
        primary_tasks=(TaskType.THINKING,),
        context_tokens=32_000,
    ),
    NimModel(
        id="mistral-large-4-1t-a52b",
        nim_name="mistralai/mistral-large-4-1t-a52b",
        label="Mistral Large 4 1T-A52B — deep reasoning & analysis",
        primary_tasks=(TaskType.REASONING,),
        context_tokens=128_000,
    ),
    NimModel(
        id="nemotron-3.5-bolt-e4b",
        nim_name="nvidia/nemotron-3.5-bolt-e4b",
        label="Nemotron 3.5 Bolt E4B (NVIDIA) — compact efficient coding",
        primary_tasks=(TaskType.SMALL_CODING,),
        context_tokens=128_000,
    ),
    NimModel(
        id="minimax-m3.1-flash",
        nim_name="minimaxai/minimax-m3.1-flash",
        label="MiniMax M3.1 Flash — fast multimodal flash",
        primary_tasks=(TaskType.FLASH,),
        context_tokens=128_000,
        vision=True,
    ),
    NimModel(
        id="nemotron-3.5-super-vl-120b-a12b",
        nim_name="nvidia/nemotron-3.5-super-vl-120b-a12b",
        label="Nemotron 3.5 Super VL 120B (NVIDIA) — flagship vision+language",
        primary_tasks=(TaskType.RESEARCH, TaskType.VISION),
        context_tokens=128_000,
        vision=True,
    ),
    NimModel(
        id="nemotron-3.5-lightning-30b-a3b",
        nim_name="nvidia/nemotron-3.5-lightning-30b-a3b",
        label="Nemotron 3.5 Lightning 30B (NVIDIA) — fast 30B general model",
        primary_tasks=(TaskType.LIGHTWEIGHT,),
        context_tokens=128_000,
    ),
)

# Map task type → primary model (populated at import time).
_TASK_MAP: dict[TaskType, NimModel] = {}
for _m in ROSTER:
    for _t in _m.primary_tasks:
        if _t not in _TASK_MAP:
            _TASK_MAP[_t] = _m

# Map short id → model for fast lookup and env-var overrides.
_ID_MAP: dict[str, NimModel] = {m.id: m for m in ROSTER}

# Default fallback when no task-specific override is found.
_DEFAULT_MODEL = _ID_MAP["nemotron-3.5-super-vl-120b-a12b"]


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------

def routing_enabled() -> bool:
    """Return True when task-aware routing is active.

    Set ``REUSECODE_MODEL_ROUTING=0`` to fall back to the single model
    configured in ``REUSECODE_MODEL`` / ``REUSECODE_AGENT_MODEL``.
    """
    return os.environ.get("REUSECODE_MODEL_ROUTING", "1").strip() not in {"0", "false", "no", "off"}


def _env_override(task: TaskType) -> NimModel | None:
    """Return the model named by ``REUSECODE_MODEL_<TASK>``, or None."""
    key = f"REUSECODE_MODEL_{task.value.upper()}"
    value = os.environ.get(key, "").strip()
    if not value:
        return None
    # Accept either a short id ("glm-5.3-flash") or full nim_name.
    if value in _ID_MAP:
        return _ID_MAP[value]
    # Try matching by nim_name (strip nvidia: prefix if present).
    nim_name = value.removeprefix("nvidia:")
    for m in ROSTER:
        if m.nim_name == nim_name or m.nim_name == value:
            return m
    return None


def route_model(task: TaskType) -> NimModel:
    """Return the best NIM model for ``task``.

    Resolution order:
    1. ``REUSECODE_MODEL_<TASK>`` environment override.
    2. Primary model for the task type from the roster.
    3. Default fallback (Nemotron 3.5 Super VL 120B).
    """
    override = _env_override(task)
    if override is not None:
        return override
    return _TASK_MAP.get(task, _DEFAULT_MODEL)


def model_by_id(model_id: str) -> NimModel | None:
    """Look up a model by its short ``id`` or ``nim_name``.

    Returns ``None`` when no match is found.
    """
    if model_id in _ID_MAP:
        return _ID_MAP[model_id]
    nim_name = model_id.removeprefix("nvidia:")
    for m in ROSTER:
        if m.nim_name == nim_name:
            return m
    return None


# ---------------------------------------------------------------------------
# Model builder
# ---------------------------------------------------------------------------

def build_nim_model(model: NimModel, settings: Settings) -> Any:
    """Construct a live pydantic-ai ``OpenAIChatModel`` for ``model``.

    Uses ``settings.llm_base_url`` and ``settings.llm_api_key`` so all NIM
    models share the same endpoint and credentials.
    """
    try:
        from pydantic_ai.models.openai import OpenAIChatModel
        from pydantic_ai.providers.openai import OpenAIProvider
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "pydantic-ai[openai] is required for model routing. "
            "Install it with `pip install 'reusecode[agent]'`."
        ) from exc

    return OpenAIChatModel(
        model.nim_name,
        provider=OpenAIProvider(
            base_url=settings.llm_base_url or None,
            api_key=settings.llm_api_key or None,
        ),
    )


# ---------------------------------------------------------------------------
# Convenience: roster description for the select_model tool
# ---------------------------------------------------------------------------

def roster_description() -> str:
    """Return a compact human-readable roster for use in tool docstrings."""
    lines = ["Available NIM models (id → label):"]
    for m in ROSTER:
        tasks = ", ".join(t.value for t in m.primary_tasks)
        lines.append(f"  {m.id:40s} — {m.label} [{tasks}]")
    return "\n".join(lines)
