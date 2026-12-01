"""Tests for the Fly.io Sprites client and gateway auto-discovery.

All tests run offline via ``httpx.MockTransport`` - no Sprites account, token
or network access required.
"""

from __future__ import annotations

import io
import json
import tarfile
from pathlib import Path

import httpx
import pytest

from reusecode.connectors.github import _extract_github_gateway, discover_github_gateway
from reusecode.sprites import (
    SpritesClient,
    SpritesError,
    _ExecFramer,
    _tar_gz,
    resolve_sprite_token,
)


def _frame(stream: int, data: bytes) -> bytes:
    return bytes([stream]) + data


def _exec_body(*chunks: bytes) -> bytes:
    """A complete exec body: framed chunks ending in the exit frame."""
    return b"".join(chunks) + b"\x03\x00"


def _client(handler) -> SpritesClient:
    transport = httpx.MockTransport(handler)
    http = httpx.AsyncClient(transport=transport, base_url="https://api.sprites.dev")
    return SpritesClient(token="test-token", client=http)


def _exec_files_handler(
    *,
    stdout: bytes = b"",
    stderr: bytes = b"",
    exit_code: int = 0,
    seen: dict | None = None,
):
    """Mock the exec wrapper flow: POST /exec returns only an exit frame, then
    the captured stdout/stderr files are served by GET /fs/read."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path.endswith("/exec"):
            if seen is not None:
                seen["query"] = request.url.query.decode()
                seen["auth"] = request.headers.get("authorization")
                seen["stdin"] = request.content
            return httpx.Response(200, content=bytes([0x03, exit_code]))
        if request.method == "PUT" and request.url.path.endswith("/fs/write"):
            if seen is not None:
                seen.setdefault("writes", []).append(
                    (request.url.params.get("path", ""), request.content)
                )
            return httpx.Response(200)
        if request.method == "DELETE" and request.url.path.endswith("/fs/delete"):
            if seen is not None:
                try:
                    seen.setdefault("deletes", []).append(json.loads(request.content).get("path", ""))
                except Exception:
                    seen.setdefault("deletes", []).append("")
            return httpx.Response(200)
        if request.method == "GET" and request.url.path.endswith("/fs/read"):
            path = request.url.params.get("path", "")
            if path.endswith(".stdout"):
                return httpx.Response(200, content=stdout)
            if path.endswith(".stderr"):
                return httpx.Response(200, content=stderr)
            return httpx.Response(404)
        return httpx.Response(404)

    return handler


# ---------------------------------------------------------------------------
# token resolution
# ---------------------------------------------------------------------------
def test_resolve_sprite_token_prefers_sprite_token(monkeypatch):
    monkeypatch.setenv("SPRITE_TOKEN", "a")
    monkeypatch.setenv("SPRITES_TOKEN", "b")
    assert resolve_sprite_token() == "a"


def test_resolve_sprite_token_falls_back(monkeypatch):
    monkeypatch.delenv("SPRITE_TOKEN", raising=False)
    monkeypatch.delenv("SPRITES_TOKEN", raising=False)
    monkeypatch.delenv("SPRITES_API_TOKEN", raising=False)
    monkeypatch.setenv("SPRITE_API_TOKEN", "c")
    assert resolve_sprite_token() == "c"


def test_resolve_sprite_token_none(monkeypatch):
    for name in ("SPRITE_TOKEN", "SPRITES_TOKEN", "SPRITES_API_TOKEN", "SPRITE_API_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    assert resolve_sprite_token() is None


# ---------------------------------------------------------------------------
# sprite lifecycle
# ---------------------------------------------------------------------------
async def test_ensure_sprite_creates_when_missing():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        if request.method == "GET":
            return httpx.Response(404, json={"error": "not found"})
        return httpx.Response(201, json={"id": "s1", "name": "reusecode", "url": "https://x.sprites.app", "status": "cold"})

    client = _client(handler)
    info = await client.ensure_sprite("reusecode")
    assert info.name == "reusecode"
    assert calls == [("GET", "/v1/sprites/reusecode"), ("POST", "/v1/sprites")]
    await client.aclose()


async def test_ensure_sprite_reuses_existing():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"id": "s1", "name": "reusecode", "url": "u", "status": "warm"})

    client = _client(handler)
    info = await client.ensure_sprite("reusecode")
    assert info.status == "warm"
    await client.aclose()


async def test_get_sprite_404_returns_none():
    client = _client(lambda r: httpx.Response(404))
    assert await client.get_sprite("nope") is None
    await client.aclose()


async def test_api_error_raises():
    client = _client(lambda r: httpx.Response(500, text="boom"))
    with pytest.raises(SpritesError):
        await client.get_sprite("x")
    await client.aclose()


async def test_delete_sprite_issues_delete_and_tolerates_missing():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        # Destroying a Sprite that does not exist should not raise (doc: "delete
        # whatever it names, quietly if the Sprite is gone").
        return httpx.Response(404, json={"error": "not found"})

    client = _client(handler)
    await client.delete_sprite("reusecode")
    assert calls == [("DELETE", "/v1/sprites/reusecode")]
    await client.aclose()


# ---------------------------------------------------------------------------
# exec
# ---------------------------------------------------------------------------
async def test_exec_sends_cmd_env_dir_params():
    seen = {}

    client = _client(_exec_files_handler(seen=seen))
    result = await client.exec("reusecode", ["bash", "-c", "echo hi"], cwd="/work", env={"A": "1"})
    assert result.ok
    assert "cmd=bash" in seen["query"] and "cmd=-c" in seen["query"]
    assert "cmd=echo%20hi" in seen["query"] or "cmd=echo+hi" in seen["query"]
    assert "dir=%2Fwork" in seen["query"] or "dir=/work" in seen["query"]
    # Env vars travel through a sourced file, never the exec URL query string.
    assert "env=" not in seen["query"]
    env_writes = [c for p, c in seen.get("writes", []) if "/reusecode-env-" in p]
    assert env_writes and b"export A=1" in env_writes[0]
    assert any("/reusecode-env-" in p for p in seen.get("deletes", []))
    assert seen["auth"] == "Bearer test-token"
    await client.aclose()


async def test_exec_reads_captured_output_files():
    client = _client(_exec_files_handler(stdout=b"out1\nout2\n", stderr=b"warn\n"))
    result = await client.exec("s", ["true"])
    assert result.returncode == 0
    assert result.stdout == "out1\nout2\n"
    assert result.stderr == "warn\n"
    await client.aclose()


async def test_exec_propagates_exit_code():
    client = _client(_exec_files_handler(exit_code=7))
    result = await client.exec("s", ["false"])
    assert result.returncode == 7
    assert not result.ok
    await client.aclose()


def test_framer_split_chunks():
    framer = _ExecFramer()
    # Simulate the server writing each frame as its own HTTP chunk.
    framer.feed(_frame(1, b"hello\n"))
    framer.feed(_frame(2, b"warn\n"))
    framer.feed(b"\x03\x07")  # exit frame, code 7
    result = framer.result(["x"], 0.01)
    assert result.stdout == "hello\n"
    assert result.stderr == "warn\n"
    assert result.returncode == 7
    assert not result.ok


def test_framer_exit_frame_held_back():
    framer = _ExecFramer()
    # Single coalesced chunk: type byte + payload + exit frame at the tail.
    framer.feed(b"\x01hello\n\x03\x00")
    result = framer.result(["x"], 0.01)
    assert result.stdout == "hello\n"
    assert result.returncode == 0


def test_framer_rejects_unknown_frame_type():
    framer = _ExecFramer()
    with pytest.raises(SpritesError):
        framer.feed(b"\x63garbage")


# ---------------------------------------------------------------------------
# filesystem / push
# ---------------------------------------------------------------------------
async def test_write_file(tmp_path: Path):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.params.get("path")
        seen["body"] = request.content
        return httpx.Response(200, json={"path": "a.txt", "size": 3, "mode": "0644"})

    client = _client(handler)
    await client.write_file("s", "/work/a.txt", b"abc")
    assert seen["path"] == "/work/a.txt"
    assert seen["body"] == b"abc"
    await client.aclose()


def test_tar_gz_excludes_heavy_dirs(tmp_path: Path):
    (tmp_path / "reusecode").mkdir()
    (tmp_path / "reusecode" / "main.py").write_text("x = 1\n")
    (tmp_path / ".venv" / "lib").mkdir(parents=True)
    (tmp_path / ".venv" / "lib" / "big.bin").write_bytes(b"0" * 1000)
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("secret")

    payload = _tar_gz(tmp_path)
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as tar:
        names = tar.getnames()
    assert "reusecode/main.py" in names
    assert not any(".venv" in n or ".git" in n for n in names)


async def test_push_directory_runs_remote_tar(tmp_path: Path):
    (tmp_path / "f.txt").write_text("data")
    seen: dict = {}

    client = _client(_exec_files_handler(stdout=b"PUSHED\n", seen=seen))
    result = await client.push_directory("s", tmp_path, "/work/reusecode")
    assert result.ok
    assert "PUSHED" in result.stdout
    assert seen["stdin"][:2] == b"\x1f\x8b"  # gzip magic
    await client.aclose()


# ---------------------------------------------------------------------------
# gateway auto-discovery
# ---------------------------------------------------------------------------
def test_extract_github_gateway_flat():
    payload = {"connectors": [{"provider": "github", "gateway_base_url": "https://api.sprites.dev/v1/gateway/github/conn_1"}]}
    assert _extract_github_gateway(payload) == "https://api.sprites.dev/v1/gateway/github/conn_1"


def test_extract_github_gateway_nested():
    payload = {"providers": {"github": {"connection": {"url": "https://gw.example.com/gateway/gh"}}}}
    assert _extract_github_gateway(payload) == "https://gw.example.com/gateway/gh"


def test_extract_github_gateway_ignores_others():
    payload = {"connectors": [{"provider": "openrouter", "url": "https://x"}]}
    assert _extract_github_gateway(payload) is None


async def test_discover_github_gateway_mocked():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"connectors": [{"provider": "github", "gateway_base_url": "https://api.sprites.dev/v1/gateway/github/conn_9"}]},
        )

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    url = await discover_github_gateway(http)
    assert url == "https://api.sprites.dev/v1/gateway/github/conn_9"


async def test_discover_github_gateway_non200():
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(403)))
    assert await discover_github_gateway(http) is None


# ---------------------------------------------------------------------------
# checkpoints
# ---------------------------------------------------------------------------
_CHECKPOINTS = [
    {"id": "cp_old", "create_time": "2026-01-01T00:00:00Z", "comment": "old"},
    {"id": "cp_new", "create_time": "2026-01-02T00:00:00Z", "comment": None},
]


def _checkpoint_handler(seen: dict | None = None):
    state = {"created": False}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path.endswith("/checkpoints"):
            items = list(_CHECKPOINTS)
            if state["created"]:
                items.append({"id": "cp_fresh", "create_time": "2026-01-03T00:00:00Z", "comment": "snap"})
            return httpx.Response(200, json=items)
        if request.method == "POST" and path.endswith("/checkpoint"):
            state["created"] = True
            if seen is not None:
                seen["checkpoint_body"] = json.loads(request.content or b"{}")
            return httpx.Response(200, content=b'{"type":"info","data":"ok"}\n')
        if request.method == "GET" and "/checkpoints/" in path:
            return httpx.Response(200, json=_CHECKPOINTS[0])
        if request.method == "POST" and path.endswith("/restore"):
            if seen is not None:
                seen["restored"] = path
            return httpx.Response(200, content=b'{"type":"info","data":"done"}\n')
        return httpx.Response(404)

    return handler


async def test_create_checkpoint_returns_new_id():
    seen = {}
    client = _client(_checkpoint_handler(seen))
    checkpoint_id = await client.create_checkpoint("s", comment="before-run")
    assert checkpoint_id == "cp_fresh"
    assert seen["checkpoint_body"] == {"comment": "before-run"}
    await client.aclose()


async def test_list_and_get_checkpoint():
    client = _client(_checkpoint_handler())
    checkpoints = await client.list_checkpoints("s")
    assert [c.id for c in checkpoints] == ["cp_old", "cp_new"]
    one = await client.get_checkpoint("s", "cp_old")
    assert one is not None and one.comment == "old"
    await client.aclose()


async def test_restore_checkpoint_posts_to_restore_endpoint():
    seen = {}
    client = _client(_checkpoint_handler(seen))
    await client.restore_checkpoint("s", "cp_old")
    assert seen["restored"].endswith("/checkpoints/cp_old/restore")
    await client.aclose()


async def test_set_url_auth_puts_url_settings():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "PUT" and request.url.path == "/v1/sprites/s1":
            seen["body"] = json.loads(request.content)
            return httpx.Response(200, json={"name": "s1"})
        return httpx.Response(404)

    client = _client(handler)
    await client.set_url_auth("s1", "public")
    assert seen["body"] == {"url_settings": {"auth": "public"}}
    await client.aclose()
