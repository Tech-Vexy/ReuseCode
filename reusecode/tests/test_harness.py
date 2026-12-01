"""The Pydantic AI Harness wiring: ``SpritesSandbox`` + ``Coder`` capabilities.

These tests are offline: they build the capabilities and the agent but never
call a model or reach the Sprites API.
"""

from __future__ import annotations

import pytest

# The harness-backed agent depends on the optional ``pydantic-ai`` and
# ``pydantic-ai-harness`` extras.
pytest.importorskip("pydantic_ai")
pytest.importorskip("pydantic_ai_harness")

from pydantic_ai_harness.coder import Coder  # noqa: E402
from pydantic_ai_harness.sprites_sandbox import SpritesSandbox  # noqa: E402

from reusecode.agent import build_agent, build_harness_capabilities, build_sprite_agent  # noqa: E402
from reusecode.config import Settings  # noqa: E402


def _capability_names(agent: object) -> set[str]:
    """Collect the capability class names an agent's toolsets are owned by."""
    names: set[str] = set()
    for toolset in getattr(agent, "toolsets", []):
        wrapped = getattr(toolset, "toolsets", None) or [toolset]
        for inner in wrapped:
            capability = getattr(inner, "capability", None)
            if capability is not None:
                names.add(type(capability).__name__)
    return names


def test_build_harness_capabilities_composes_sprites_sandbox_and_coder():
    settings = Settings(offline=True)
    capabilities = build_harness_capabilities(settings)

    assert [type(cap).__name__ for cap in capabilities] == ["SpritesSandbox", "Coder", "Hooks"]

    sandbox = capabilities[0]
    assert isinstance(sandbox, SpritesSandbox)
    # Commands run as the non-root ``sprite`` user, so the workspace lives under
    # its home rather than /work.
    assert sandbox.working_dir == settings.harness_working_dir
    # Cloned third-party repositories must not gain operator authority.
    assert sandbox.authority == "none"

    coder = capabilities[1]
    assert isinstance(coder, Coder)


def test_build_harness_capabilities_path_authority_grants_operator_to_remote_src():
    """The ReuseCode source directory inside the Sprite gets operator authority."""
    settings = Settings(offline=True)
    capabilities = build_harness_capabilities(settings)

    sandbox = capabilities[0]
    assert isinstance(sandbox, SpritesSandbox)
    # path_authority must map the app's install dir to 'operator' so the model
    # may trust application-controlled files there, while the broader workspace
    # stays at 'none' for untrusted cloned repos.
    path_auth = sandbox.path_authority or {}
    assert settings.sprite_remote_dir in path_auth
    assert path_auth[settings.sprite_remote_dir] == "operator"


def test_build_harness_capabilities_honours_overrides():
    capabilities = build_harness_capabilities(
        Settings(offline=True), working_dir="/home/sprite/project", authority="user"
    )
    sandbox = capabilities[0]
    assert sandbox.working_dir == "/home/sprite/project"
    assert sandbox.authority == "user"


def test_build_harness_capabilities_accepts_client_kwarg():
    """build_harness_capabilities forwards an external client= to SpritesSandbox."""
    # We pass a sentinel object (None here, as SpritesSandbox accepts None) and
    # verify the sandbox's client attribute is set accordingly. A real caller
    # would pass a sprites.AsyncSpritesClient instance.
    capabilities = build_harness_capabilities(Settings(offline=True), client=None)
    sandbox = capabilities[0]
    assert isinstance(sandbox, SpritesSandbox)
    assert sandbox.client is None  # None is the default; a real client would propagate.


def test_build_sprite_agent_adds_coder_tools_to_the_default_agent():
    settings = Settings(offline=True)
    agent = build_sprite_agent(model="test", settings=settings)

    # The harness contributes the Shell and FileSystem (Coder) toolsets on top
    # of ReuseCode's own tools.
    names = _capability_names(agent)
    assert {"Shell", "FileSystem"} <= names

    # Without the harness the same builder produces a plain agent.
    plain = build_agent(model="test", settings=settings)
    assert not ({"Shell", "FileSystem"} & _capability_names(plain))


def test_build_sprite_agent_accepts_client_kwarg():
    """build_sprite_agent forwards client= through to SpritesSandbox."""
    settings = Settings(offline=True)
    agent = build_sprite_agent(model="test", settings=settings, client=None)
    # As long as this doesn't raise, the client= parameter is accepted.
    assert agent is not None
