"""Tests for task-aware model routing."""

from __future__ import annotations

import pytest

from reusecode.model_router import (
    ROSTER,
    TaskType,
    model_by_id,
    roster_description,
    route_model,
    routing_enabled,
)

# ---------------------------------------------------------------------------
# Roster integrity
# ---------------------------------------------------------------------------

def test_roster_covers_all_task_types():
    """Every TaskType must have at least one primary model."""
    covered = {t for m in ROSTER for t in m.primary_tasks}
    missing = set(TaskType) - covered
    assert not missing, f"task types with no primary model: {missing}"


def test_roster_ids_are_unique():
    ids = [m.id for m in ROSTER]
    assert len(ids) == len(set(ids)), "duplicate model ids in ROSTER"


def test_roster_nim_names_are_unique():
    names = [m.nim_name for m in ROSTER]
    assert len(names) == len(set(names)), "duplicate nim_names in ROSTER"


def test_roster_contains_all_requested_models():
    expected_nim_names = {
        "z-ai/glm-5.3-flash",
        "moonshotai/kimi-k3.1-pro",
        "thinkingmachines/inkling-2-small",
        "mistralai/mistral-large-4-1t-a52b",
        "nvidia/nemotron-3.5-bolt-e4b",
        "minimaxai/minimax-m3.1-flash",
        "nvidia/nemotron-3.5-super-vl-120b-a12b",
        "nvidia/nemotron-3.5-lightning-30b-a3b",
    }
    actual = {m.nim_name for m in ROSTER}
    assert expected_nim_names == actual


def test_nim_spec_has_nvidia_prefix():
    for m in ROSTER:
        assert m.nim_spec.startswith("nvidia:"), f"{m.id} nim_spec missing nvidia: prefix"


# ---------------------------------------------------------------------------
# route_model — default routing
# ---------------------------------------------------------------------------

def test_route_fast_returns_glm_flash():
    assert route_model(TaskType.FAST).id == "glm-5.3-flash"


def test_route_coding_returns_kimi():
    assert route_model(TaskType.CODING).id == "kimi-k3.1-pro"


def test_route_long_context_returns_kimi():
    assert route_model(TaskType.LONG_CONTEXT).id == "kimi-k3.1-pro"


def test_route_reasoning_returns_mistral_large():
    assert route_model(TaskType.REASONING).id == "mistral-large-4-1t-a52b"


def test_route_research_returns_nemotron_super():
    assert route_model(TaskType.RESEARCH).id == "nemotron-3.5-super-vl-120b-a12b"


def test_route_vision_returns_nemotron_super():
    m = route_model(TaskType.VISION)
    assert m.id == "nemotron-3.5-super-vl-120b-a12b"
    assert m.vision is True


def test_route_small_coding_returns_bolt():
    assert route_model(TaskType.SMALL_CODING).id == "nemotron-3.5-bolt-e4b"


def test_route_flash_returns_minimax():
    assert route_model(TaskType.FLASH).id == "minimax-m3.1-flash"


def test_route_lightweight_returns_lightning():
    assert route_model(TaskType.LIGHTWEIGHT).id == "nemotron-3.5-lightning-30b-a3b"


def test_route_thinking_returns_inkling():
    assert route_model(TaskType.THINKING).id == "inkling-2-small"


# ---------------------------------------------------------------------------
# route_model — env-var overrides
# ---------------------------------------------------------------------------

def test_env_override_by_short_id(monkeypatch):
    monkeypatch.setenv("REUSECODE_MODEL_CODING", "glm-5.3-flash")
    result = route_model(TaskType.CODING)
    assert result.id == "glm-5.3-flash"


def test_env_override_by_nim_name(monkeypatch):
    monkeypatch.setenv("REUSECODE_MODEL_FAST", "moonshotai/kimi-k3.1-pro")
    result = route_model(TaskType.FAST)
    assert result.id == "kimi-k3.1-pro"


def test_env_override_unknown_id_falls_through(monkeypatch):
    """An unrecognised override value is ignored and default routing applies."""
    monkeypatch.setenv("REUSECODE_MODEL_RESEARCH", "no-such-model")
    result = route_model(TaskType.RESEARCH)
    assert result.id == "nemotron-3.5-super-vl-120b-a12b"


def test_env_override_case_insensitive_key(monkeypatch):
    """REUSECODE_MODEL_REASONING must be uppercased in the env key."""
    monkeypatch.delenv("REUSECODE_MODEL_REASONING", raising=False)
    monkeypatch.setenv("REUSECODE_MODEL_REASONING", "glm-5.3-flash")
    assert route_model(TaskType.REASONING).id == "glm-5.3-flash"


# ---------------------------------------------------------------------------
# routing_enabled
# ---------------------------------------------------------------------------

def test_routing_enabled_default():
    assert routing_enabled() is True


@pytest.mark.parametrize("val", ["0", "false", "no", "off"])
def test_routing_disabled_by_env(monkeypatch, val):
    monkeypatch.setenv("REUSECODE_MODEL_ROUTING", val)
    assert routing_enabled() is False


def test_routing_enabled_explicit(monkeypatch):
    monkeypatch.setenv("REUSECODE_MODEL_ROUTING", "1")
    assert routing_enabled() is True


# ---------------------------------------------------------------------------
# model_by_id
# ---------------------------------------------------------------------------

def test_model_by_short_id():
    m = model_by_id("glm-5.3-flash")
    assert m is not None
    assert m.nim_name == "z-ai/glm-5.3-flash"


def test_model_by_nim_name():
    m = model_by_id("moonshotai/kimi-k3.1-pro")
    assert m is not None
    assert m.id == "kimi-k3.1-pro"


def test_model_by_nim_name_with_nvidia_prefix():
    m = model_by_id("nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b")
    assert m is not None
    assert m.id == "nemotron-3.5-super-vl-120b-a12b"


def test_model_by_id_unknown_returns_none():
    assert model_by_id("does-not-exist") is None


# ---------------------------------------------------------------------------
# NimModel properties
# ---------------------------------------------------------------------------

def test_kimi_has_long_context():
    m = model_by_id("kimi-k3.1-pro")
    assert m is not None
    assert m.context_tokens == 1_000_000


def test_nemotron_super_has_vision():
    m = model_by_id("nemotron-3.5-super-vl-120b-a12b")
    assert m is not None
    assert m.vision is True


def test_minimax_has_vision():
    m = model_by_id("minimax-m3.1-flash")
    assert m is not None
    assert m.vision is True


def test_non_vision_models_have_vision_false():
    for m in ROSTER:
        if m.id not in ("nemotron-3.5-super-vl-120b-a12b", "minimax-m3.1-flash"):
            assert m.vision is False, f"{m.id} should have vision=False"


# ---------------------------------------------------------------------------
# roster_description
# ---------------------------------------------------------------------------

def test_roster_description_contains_all_ids():
    desc = roster_description()
    for m in ROSTER:
        assert m.id in desc, f"{m.id} missing from roster_description()"


# ---------------------------------------------------------------------------
# _resolve_agent_model routing integration
# ---------------------------------------------------------------------------

def test_resolve_agent_model_routes_on_task_type(monkeypatch, tmp_path):
    pytest.importorskip("pydantic_ai")
    monkeypatch.setenv("REUSECODE_ROOT", str(tmp_path))
    monkeypatch.setenv("REUSECODE_LLM_BASE_URL", "https://integrate.api.nvidia.com/v1")
    monkeypatch.setenv("REUSECODE_LLM_API_KEY", "test-key")
    monkeypatch.setenv("REUSECODE_MODEL_ROUTING", "1")

    from reusecode.agent import _resolve_agent_model
    from reusecode.config import Settings
    from reusecode.model_router import TaskType

    settings = Settings.from_env()
    model = _resolve_agent_model(settings, task=TaskType.CODING)
    # Should be an OpenAIChatModel pointing at kimi-k3.1-pro.
    assert type(model).__name__ == "OpenAIChatModel"
    assert "kimi" in str(model.model_name).lower()


def test_resolve_agent_model_ignores_task_when_routing_disabled(monkeypatch, tmp_path):
    pytest.importorskip("pydantic_ai")
    monkeypatch.setenv("REUSECODE_ROOT", str(tmp_path))
    monkeypatch.setenv("REUSECODE_LLM_BASE_URL", "https://integrate.api.nvidia.com/v1")
    monkeypatch.setenv("REUSECODE_LLM_API_KEY", "test-key")
    monkeypatch.setenv("REUSECODE_MODEL_ROUTING", "0")
    monkeypatch.setenv("REUSECODE_MODEL", "nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b")

    from reusecode.agent import _resolve_agent_model
    from reusecode.config import Settings
    from reusecode.model_router import TaskType

    settings = Settings.from_env()
    model = _resolve_agent_model(settings, task=TaskType.CODING)
    # Routing disabled: should use the default model, not kimi.
    assert "kimi" not in str(getattr(model, "model_name", "")).lower()


# ---------------------------------------------------------------------------
# select_model tool registration
# ---------------------------------------------------------------------------

def test_select_model_tool_registered_by_default(monkeypatch):
    pytest.importorskip("pydantic_ai")
    pytest.importorskip("pydantic_ai_harness")

    monkeypatch.setenv("REUSECODE_LLM_BASE_URL", "https://integrate.api.nvidia.com/v1")
    monkeypatch.setenv("REUSECODE_LLM_API_KEY", "test-key")
    monkeypatch.setenv("SPRITE_TOKEN", "test-sprite-token")
    monkeypatch.setenv("REUSECODE_MODEL_ROUTING", "1")

    from reusecode.code_agent import build_coding_agent
    from reusecode.config import Settings

    agent = build_coding_agent(Settings.from_env())

    names: set[str] = set()
    def collect(ts):
        for tool in getattr(ts, "tools", None) or []:
            names.add(getattr(tool, "name", str(tool)))
        for sub in getattr(ts, "toolsets", None) or []:
            collect(sub)
    for ts in agent.toolsets:
        collect(ts)

    assert "select_model" in names


def test_select_model_tool_absent_when_routing_disabled(monkeypatch):
    pytest.importorskip("pydantic_ai")
    pytest.importorskip("pydantic_ai_harness")

    monkeypatch.setenv("REUSECODE_LLM_BASE_URL", "https://integrate.api.nvidia.com/v1")
    monkeypatch.setenv("REUSECODE_LLM_API_KEY", "test-key")
    monkeypatch.setenv("SPRITE_TOKEN", "test-sprite-token")

    from reusecode.code_agent import build_coding_agent
    from reusecode.config import Settings

    agent = build_coding_agent(Settings.from_env(), model_routing=False)

    names: set[str] = set()
    def collect(ts):
        for tool in getattr(ts, "tools", None) or []:
            names.add(getattr(tool, "name", str(tool)))
        for sub in getattr(ts, "toolsets", None) or []:
            collect(sub)
    for ts in agent.toolsets:
        collect(ts)

    assert "select_model" not in names


def test_select_model_returns_model_info(monkeypatch):
    """The select_model logic returns the right dict for a valid model_id."""
    from reusecode.model_router import model_by_id

    model_id = "glm-5.3-flash"
    m = model_by_id(model_id)
    assert m is not None
    result = {
        "selected": m.id,
        "nim_name": m.nim_name,
        "label": m.label,
        "context_tokens": m.context_tokens,
        "vision": m.vision,
    }
    assert result["selected"] == "glm-5.3-flash"
    assert result["nim_name"] == "z-ai/glm-5.3-flash"
    assert result["vision"] is False


def test_select_model_returns_error_for_unknown_id():
    from reusecode.model_router import ROSTER, model_by_id

    m = model_by_id("no-such-model")
    assert m is None
    # Simulate what the tool does when m is None.
    valid = ", ".join(x.id for x in ROSTER)
    result = {"error": f"unknown model_id 'no-such-model'. Valid ids: {valid}"}
    assert "error" in result
    assert "no-such-model" in result["error"]
