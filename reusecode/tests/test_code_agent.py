"""Tests for the pydantic-ai-harness Sprite coding agent (optional extra)."""

from __future__ import annotations

import pytest

pydantic_ai = pytest.importorskip("pydantic_ai")
pytest.importorskip("pydantic_ai_harness")

from reusecode.code_agent import (  # noqa: E402
    DEFAULT_WORKING_DIR,
    build_coding_agent,
    harness_available,
    history_from_json,
    history_to_json,
    load_workspace_ref,
    save_workspace_ref,
    workspace_ref_of,
)
from reusecode.config import Settings, WorkspacePaths  # noqa: E402


def test_harness_available():
    assert harness_available() is True


def test_build_coding_agent_uses_openai_compatible_model(monkeypatch):
    monkeypatch.setenv("REUSECODE_LLM_BASE_URL", "https://integrate.api.nvidia.com/v1")
    monkeypatch.setenv("REUSECODE_LLM_API_KEY", "test-key")
    monkeypatch.setenv("SPRITE_TOKEN", "test-sprite-token")
    agent = build_coding_agent(Settings.from_env())
    assert type(agent.model).__name__ == "OpenAIChatModel"
    # SpritesSandbox + Coder capabilities are folded into the root capability.
    root = repr(agent.root_capability)
    assert "SpritesSandbox" in root
    assert "FileSystem" in root and "Shell" in root


def test_workspace_ref_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("REUSECODE_ROOT", str(tmp_path))
    paths = WorkspacePaths()
    assert load_workspace_ref(paths) is None

    from pydantic_ai.workspaces import WorkspaceRef

    ref = WorkspaceRef(provider="sprites", id="pydantic-ai-test-1")
    save_workspace_ref(paths, ref)
    loaded = load_workspace_ref(paths)
    assert loaded is not None
    assert (loaded.provider, loaded.id) == ("sprites", "pydantic-ai-test-1")

    save_workspace_ref(paths, None)
    assert load_workspace_ref(paths) is None


def test_history_json_roundtrip():
    assert history_from_json("") == []
    assert history_from_json("not json") == []
    raw = history_to_json([])
    assert history_from_json(raw) == []


def test_workspace_ref_of_result():
    class _Fake:
        pass

    fake = _Fake()
    assert workspace_ref_of(fake) is None


def test_default_working_dir_is_sprite_home():
    assert DEFAULT_WORKING_DIR.startswith("/home/sprite")


# ---------------------------------------------------------------------------
# Sprite service tools (manage / inspect)
# ---------------------------------------------------------------------------
import types  # noqa: E402

import httpx  # noqa: E402

import reusecode.code_agent as code_agent  # noqa: E402
from reusecode.code_agent import (  # noqa: E402
    DeployState,
    ServiceHealthReport,
    _create_sprite_checkpoint_impl,
    _inspect_sprite_service_impl,
    _manage_sprite_service_impl,
)


class _FakeState:
    def __init__(self, status="running"):
        self.status = status
        self.pid = 4321
        self.restart_count = 0


class _FakeService:
    def __init__(self):
        self.name = "web-app"
        self.cmd = "bash"
        self.args = ["-c", "uvicorn main:app"]
        self.http_port = 8080
        self.state = _FakeState()


class _FakeLogPath:
    def __init__(self, text):
        self._text = text

    async def read_text(self):
        return self._text


class _FakeFS:
    def __init__(self, text="boot\nready\n"):
        self._text = text

    def __call__(self, working_dir="/"):
        return self

    def __truediv__(self, other):
        return _FakeLogPath(self._text)


class _FakeSprite:
    def __init__(self, *, status="running", url="http://sprite.test", log_text="boot\nready\n"):
        self.url = url
        self.url_settings = None
        self._status = status
        self._log_text = log_text
        self.services_created = []

    async def get_service(self, name):
        svc = _FakeService()
        svc.state = _FakeState(self._status)
        return svc

    async def list_services(self):
        return [_FakeService()]

    async def create_service(self, name, cmd, **kwargs):
        self.services_created.append((name, cmd, kwargs))
        return iter([types.SimpleNamespace(type="started")])

    async def start_service(self, name):
        return iter([types.SimpleNamespace(type="started")])

    async def stop_service(self, name):
        return iter([types.SimpleNamespace(type="stopped")])

    async def delete_service(self, name):
        return None

    def filesystem(self, working_dir="/"):
        return _FakeFS(self._log_text)

    async def create_checkpoint(self, comment=""):
        self.checkpoint_comment = comment
        return iter(
            [
                types.SimpleNamespace(data="snapshotting..."),
                types.SimpleNamespace(data="Checkpoint cp_42 created"),
            ]
        )

    async def list_checkpoints(self):
        return [types.SimpleNamespace(id="cp_fallback")]

    async def restore_checkpoint(self, checkpoint_id):
        self.restored_to = checkpoint_id
        return iter([types.SimpleNamespace(data="restored")])


def _ctx(sprite, deps=None):
    return types.SimpleNamespace(
        workspace=types.SimpleNamespace(backend=object()), deps=deps
    )


@pytest.fixture
def fake_sprite(monkeypatch):
    sprite = _FakeSprite()

    async def _fake_sprite_for_ctx(ctx):
        return sprite

    monkeypatch.setattr(code_agent, "_sprite_for_ctx", _fake_sprite_for_ctx)
    return sprite


async def test_manage_sprite_service_list(fake_sprite):
    out = await _manage_sprite_service_impl(_ctx(fake_sprite), "list")
    assert out["services"][0]["name"] == "web-app"
    assert out["services"][0]["status"] == "running"


async def test_manage_sprite_service_create_requires_cmd(fake_sprite):
    with pytest.raises(ValueError, match="requires cmd"):
        await _manage_sprite_service_impl(_ctx(fake_sprite), "create")


async def test_manage_sprite_service_create_passes_http_port(fake_sprite):
    out = await _manage_sprite_service_impl(
        _ctx(fake_sprite),
        "create",
        cmd="bash",
        args=["-c", "uvicorn main:app --port 8080"],
        http_port=8080,
        working_dir="/home/sprite/project",
    )
    assert out["created"] == "web-app"
    name, cmd, kwargs = fake_sprite.services_created[0]
    assert name == "web-app" and cmd == "bash"
    assert kwargs["http_port"] == 8080
    assert kwargs["dir"] == "/home/sprite/project"


def _mock_httpx(monkeypatch, handler):
    real = httpx.AsyncClient

    def factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)


async def test_inspect_sprite_service_healthy(fake_sprite, monkeypatch):
    _mock_httpx(monkeypatch, lambda r: httpx.Response(200, text="ok"))
    report = await _inspect_sprite_service_impl(_ctx(fake_sprite), "web-app")
    assert isinstance(report, ServiceHealthReport)
    assert report.healthy is True
    assert report.http_status == 200
    assert report.status == "running"
    assert report.recent_logs == ["boot", "ready"]


async def test_inspect_sprite_service_unhealthy_retries_with_logs(fake_sprite, monkeypatch):
    from pydantic_ai import ModelRetry

    _mock_httpx(monkeypatch, lambda r: httpx.Response(502, text="bad gateway"))
    with pytest.raises(ModelRetry, match="failed health verification") as excinfo:
        await _inspect_sprite_service_impl(_ctx(fake_sprite), "web-app")
    assert "boot" in str(excinfo.value) or "ready" in str(excinfo.value)


async def test_inspect_sprite_service_stopped_service(fake_sprite, monkeypatch):
    from pydantic_ai import ModelRetry

    fake_sprite._status = "stopped"
    _mock_httpx(monkeypatch, lambda r: httpx.Response(200, text="ok"))
    with pytest.raises(ModelRetry):
        await _inspect_sprite_service_impl(_ctx(fake_sprite), "web-app")


async def test_inspect_sprite_service_no_retry_when_disabled(fake_sprite, monkeypatch):
    _mock_httpx(monkeypatch, lambda r: httpx.Response(500, text="err"))
    report = await _inspect_sprite_service_impl(
        _ctx(fake_sprite), "web-app", fail_on_unhealthy=False
    )
    assert report.healthy is False
    assert report.http_status == 500


# ---------------------------------------------------------------------------
# checkpoints & auto-rollback
# ---------------------------------------------------------------------------
async def test_create_sprite_checkpoint_records_deps(fake_sprite):
    deps = DeployState()
    result = await _create_sprite_checkpoint_impl(_ctx(fake_sprite, deps), "before edits")
    assert result.checkpoint_id == "cp_42"
    assert fake_sprite.checkpoint_comment == "before edits"
    assert deps.last_checkpoint_id == "cp_42"


async def test_create_sprite_checkpoint_falls_back_to_list(fake_sprite):
    async def _no_id(comment=""):
        return iter([types.SimpleNamespace(data="done")])

    fake_sprite.create_checkpoint = _no_id
    result = await _create_sprite_checkpoint_impl(_ctx(fake_sprite), "x")
    assert result.checkpoint_id == "cp_fallback"


async def test_inspect_auto_rollback_restores_last_checkpoint(fake_sprite, monkeypatch):
    from pydantic_ai import ModelRetry

    _mock_httpx(monkeypatch, lambda r: httpx.Response(502, text="bad"))
    deps = DeployState(last_checkpoint_id="cp_42")
    with pytest.raises(ModelRetry, match="restored Sprite to checkpoint 'cp_42'"):
        await _inspect_sprite_service_impl(_ctx(fake_sprite, deps), "web-app")
    assert fake_sprite.restored_to == "cp_42"


async def test_inspect_rollback_uses_explicit_checkpoint_id(fake_sprite, monkeypatch):
    from pydantic_ai import ModelRetry

    _mock_httpx(monkeypatch, lambda r: httpx.Response(500, text="err"))
    with pytest.raises(ModelRetry):
        await _inspect_sprite_service_impl(
            _ctx(fake_sprite), "web-app", checkpoint_id="cp_explicit"
        )
    assert fake_sprite.restored_to == "cp_explicit"


async def test_inspect_no_rollback_without_checkpoint(fake_sprite, monkeypatch):
    from pydantic_ai import ModelRetry

    _mock_httpx(monkeypatch, lambda r: httpx.Response(500, text="err"))
    with pytest.raises(ModelRetry, match="No checkpoint available"):
        await _inspect_sprite_service_impl(_ctx(fake_sprite), "web-app")
    assert not hasattr(fake_sprite, "restored_to")


async def test_inspect_auto_rollback_disabled(fake_sprite, monkeypatch):
    from pydantic_ai import ModelRetry

    _mock_httpx(monkeypatch, lambda r: httpx.Response(500, text="err"))
    deps = DeployState(last_checkpoint_id="cp_42")
    with pytest.raises(ModelRetry, match="No checkpoint available"):
        await _inspect_sprite_service_impl(
            _ctx(fake_sprite, deps), "web-app", auto_rollback=False
        )
    assert not hasattr(fake_sprite, "restored_to")
