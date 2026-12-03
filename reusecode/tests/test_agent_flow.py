"""The Pydantic AI wiring: a scripted model drives ReuseCode's tools for real.

``build_agent`` is the conversational entry point. These tests replace the
model with a deterministic ``FunctionModel`` so the tool-call loop can be
exercised offline: each scripted step names a tool, the real tool runs against a
real :class:`ReuseCodeAgent`, and the final text ends the run.
"""

from __future__ import annotations

import pytest

# The conversational agent depends on the optional ``pydantic-ai`` extra.
pydantic_ai = pytest.importorskip("pydantic_ai")

from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart  # noqa: E402
from pydantic_ai.models.function import FunctionModel  # noqa: E402

from reusecode.agent import AGENT_INSTRUCTIONS, ReuseCodeAgent, build_agent  # noqa: E402
from reusecode.config import Settings, WorkspacePaths  # noqa: E402
from reusecode.connectors.github import FixtureGitHubConnector  # noqa: E402

from .conftest import IDEA  # noqa: E402


def _scripted(steps: list[tuple[str, dict]]) -> object:
    """A FunctionModel callback that replays tool calls, then returns final text."""
    remaining = list(steps)

    def respond(messages: object, info: object) -> ModelResponse:
        if remaining:
            name, args = remaining.pop(0)
            return ModelResponse(parts=[ToolCallPart(tool_name=name, args=args)])
        return ModelResponse(parts=[TextPart(content="done")])

    return respond


def test_agent_instructions_encode_the_reuse_discipline():
    assert "discover before you generate" in AGENT_INSTRUCTIONS
    assert "Never begin implementation before a verdict" in AGENT_INSTRUCTIONS
    assert "README claim is NOT proof" in AGENT_INSTRUCTIONS
    assert "define_requirements" in AGENT_INSTRUCTIONS
    assert "similar existing projects" in AGENT_INSTRUCTIONS


async def test_scripted_model_drives_the_tool_pipeline(tmp_path, monkeypatch):
    monkeypatch.setenv("REUSECODE_OFFLINE", "1")
    paths = WorkspacePaths(root=tmp_path / "work")
    deps = ReuseCodeAgent(
        settings=Settings(offline=True),
        paths=paths,
        connector=FixtureGitHubConnector(),
    )

    model = FunctionModel(
        _scripted(
            [
                ("verify_connector", {}),
                ("search_repos", {"idea": IDEA}),
                ("repo_info", {"full_name": "schoolflow/schoolflow"}),
                ("inspect_repo", {"full_name": "schoolflow/schoolflow", "deep": True, "idea": IDEA}),
                ("score_repo", {"full_name": "schoolflow/schoolflow", "idea": IDEA}),
                ("generate_report", {"idea": IDEA}),
            ]
        )
    )
    agent = build_agent(model=model)

    try:
        result = await agent.run(IDEA, deps=deps)
    finally:
        await deps.aclose()

    # The run ended on the model's plain-text output.
    assert result.output == "done"

    # Every scripted tool actually ran against the ReuseCodeAgent deps.
    assert deps._connector_status is not None
    assert deps._connector_status.reachable is True
    assert "schoolflow/schoolflow" in deps._metadata
    assert "schoolflow/schoolflow" in deps._inspections
    assert deps._evaluations["schoolflow/schoolflow"].verdict == "Fork"

    # generate_report wrote the plan through the tool, not the pipeline.
    assert paths.reuse_plan_path.is_file()

    # The tools returned packed JSON to the model.
    returns = [
        part.content
        for message in result.all_messages()
        for part in message.parts
        if part.part_kind == "tool-return"
    ]
    assert returns
    joined = "\n".join(str(item) for item in returns)
    assert "schoolflow/schoolflow" in joined
    assert "plan_path" in joined
