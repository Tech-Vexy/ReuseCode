"""Fly.io Sprites integration.

Sprites are persistent, hardware-isolated Linux VMs on Fly.io
(``api.sprites.dev``). ReuseCode is designed to *run inside* a Sprite: the
agent's workspace, clones and test runs all happen on the Sprite's persistent
filesystem, and the GitHub Sprites Connector gateway authenticates the calls
because they originate from a Sprite.

This module is the controller side: it provisions (or attaches to) a named
Sprite over the Sprites REST API, pushes the ReuseCode source tree into it,
and runs commands there. It uses only ``httpx`` - no extra SDK dependency.

Token resolution order (first non-empty wins):
``SPRITE_TOKEN`` -> ``SPRITES_TOKEN`` -> ``SPRITES_API_TOKEN`` ->
``SPRITE_API_TOKEN``.

The token is only ever sent as an ``Authorization: Bearer`` header to
``api.sprites.dev``; it is never written to disk or logged.
"""

from __future__ import annotations

import hashlib
import io
import os
import shlex
import tarfile
import time
import uuid
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel

__all__ = [
    "SpritesError",
    "SpriteInfo",
    "ExecResult",
    "SpritesClient",
    "resolve_sprite_token",
    "DEFAULT_API_BASE",
    "GATEWAY_LIST_URL",
    "CONNECTOR_LIST_URL",
]

DEFAULT_API_BASE = "https://api.sprites.dev"
GATEWAY_LIST_URL = f"{DEFAULT_API_BASE}/v1/gateway/list"
CONNECTOR_LIST_URL = f"{DEFAULT_API_BASE}/v1/oauth/connections"

_TOKEN_ENV_VARS = ("SPRITE_TOKEN", "SPRITES_TOKEN", "SPRITES_API_TOKEN", "SPRITE_API_TOKEN")


def resolve_sprite_token() -> str | None:
    """Return the Sprites API token from the environment, if configured."""
    for name in _TOKEN_ENV_VARS:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return None


class SpritesError(RuntimeError):
    """Raised when the Sprites API cannot satisfy a request."""


class SpriteInfo(BaseModel):
    """Subset of the Sprite resource returned by the API."""

    id: str = ""
    name: str
    url: str = ""
    status: str = ""
    organization: str = ""


class SpriteCheckpoint(BaseModel):
    """Point-in-time filesystem snapshot of a Sprite."""

    id: str
    create_time: str = ""
    comment: str | None = None
    history: list[str] | None = None


class ExecResult(BaseModel):
    """Result of a non-TTY command executed inside a Sprite."""

    argv: list[str]
    returncode: int | None = None
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    duration_seconds: float = 0.0
    raw: str = ""

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out


class SpritesClient:
    """Minimal async client for the Sprites REST API."""

    def __init__(
        self,
        token: str | None = None,
        *,
        base_url: str = DEFAULT_API_BASE,
        timeout: float = 60.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._token = token if token is not None else resolve_sprite_token()
        self._base = base_url.rstrip("/")
        self._client = client
        self._owns_client = client is None
        self._timeout = timeout

    # -- plumbing ----------------------------------------------------------
    async def _aclient(self) -> httpx.AsyncClient:
        if self._client is None:
            headers = {"User-Agent": "reusecode/0.1"}
            if self._token:
                headers["Authorization"] = f"Bearer {self._token}"
            self._client = httpx.AsyncClient(
                base_url=self._base, headers=headers, timeout=self._timeout, follow_redirects=True
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and self._owns_client:
            await self._client.aclose()
            self._client = None

    def _auth_headers(self) -> dict[str, str]:
        # Per-request auth so a shared injected client still gets credentials.
        return {"Authorization": f"Bearer {self._token}"} if self._token else {}

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        client = await self._aclient()
        headers = dict(kwargs.pop("headers", {}) or {})
        headers.update(self._auth_headers())
        try:
            resp = await client.request(method, path, headers=headers, **kwargs)
        except httpx.HTTPError as exc:
            raise SpritesError(f"sprites request failed: {exc}") from exc
        if resp.status_code == 404:
            return resp
        if resp.status_code >= 400:
            raise SpritesError(f"HTTP {resp.status_code} for {method} {path}: {resp.text[:300]}")
        return resp

    # -- sprites ------------------------------------------------------------
    async def get_sprite(self, name: str) -> SpriteInfo | None:
        resp = await self._request("GET", f"/v1/sprites/{name}")
        if resp.status_code == 404:
            return None
        return SpriteInfo(**resp.json())

    async def create_sprite(self, name: str, *, public_url: bool = False) -> SpriteInfo:
        body: dict[str, Any] = {"name": name}
        if public_url:
            body["url_settings"] = {"auth": "public"}
        resp = await self._request("POST", "/v1/sprites", json=body)
        return SpriteInfo(**resp.json())

    async def ensure_sprite(self, name: str, *, public_url: bool = False) -> SpriteInfo:
        """Return the named Sprite, creating it if it does not exist."""
        existing = await self.get_sprite(name)
        if existing is not None:
            return existing
        return await self.create_sprite(name, public_url=public_url)

    async def delete_sprite(self, name: str) -> None:
        await self._request("DELETE", f"/v1/sprites/{name}")

    # -- exec -----------------------------------------------------------------
    async def exec(
        self,
        name: str,
        argv: list[str],
        *,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        stdin: bytes | None = None,
        timeout: float | None = None,
    ) -> ExecResult:
        """Run a non-TTY command inside the Sprite.

        The HTTP exec endpoint frames stdout/stderr without lengths, so large
        or interleaved output cannot be parsed reliably. ``exec`` therefore
        runs the command under a tiny shell wrapper that redirects stdout and
        stderr to files, then reads those files back through the filesystem
        API. The HTTP response only carries the exit frame.
        """
        if not argv:
            raise SpritesError("exec requires a non-empty argv")
        exec_id = uuid.uuid4().hex
        stdout_path = f"/tmp/reusecode-exec-{exec_id}.stdout"
        stderr_path = f"/tmp/reusecode-exec-{exec_id}.stderr"
        env_path = f"/tmp/reusecode-env-{exec_id}"
        script = (
            f'out="{stdout_path}"; err="{stderr_path}"; '
            'umask 077; mkdir -p /tmp && '
        )
        cleanup = ""
        if env:
            # Secrets must not travel in the exec URL (query strings can end up
            # in API logs). Write them to a private file and source it instead.
            env_body = "".join(f"export {key}={shlex.quote(str(value))}\n" for key, value in env.items())
            await self.write_file(name, env_path, env_body.encode("utf-8"))
            script += f'chmod 600 "{env_path}" 2>/dev/null; . "{env_path}"; '
            cleanup = f'rm -f "{env_path}"; '
        script += (
            '"$@" >"$out" 2>"$err"; rc=$?; '
            f'{cleanup}'
            'exit "$rc"'
        )
        remote_argv = ["bash", "-c", script, "reusecode-exec", *argv]
        try:
            transport = await self._exec_http(
                name, remote_argv, cwd=cwd, stdin=stdin, timeout=timeout
            )
        finally:
            if env:
                try:
                    await self.delete_path(name, env_path)
                except SpritesError:
                    pass
        if transport.timed_out or transport.returncode is None:
            return ExecResult(
                argv=argv,
                returncode=transport.returncode,
                timed_out=transport.timed_out,
                duration_seconds=transport.duration_seconds,
            )
        try:
            stdout = await self.read_file(name, stdout_path, max_bytes=512_000)
        except SpritesError:
            stdout = b""
        try:
            stderr = await self.read_file(name, stderr_path, max_bytes=512_000)
        except SpritesError:
            stderr = b""
        for path in (stdout_path, stderr_path):
            try:
                await self.delete_path(name, path)
            except SpritesError:
                pass
        stdout_text = stdout.decode("utf-8", errors="replace")
        stderr_text = stderr.decode("utf-8", errors="replace")
        return ExecResult(
            argv=argv,
            returncode=transport.returncode,
            stdout=stdout_text,
            stderr=stderr_text,
            duration_seconds=transport.duration_seconds,
            raw=stdout_text,
        )

    async def _exec_http(
        self,
        name: str,
        argv: list[str],
        *,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        stdin: bytes | None = None,
        timeout: float | None = None,
    ) -> ExecResult:
        """POST to ``/exec`` and decode the (tiny) framed response body."""
        if not argv:
            raise SpritesError("exec requires a non-empty argv")
        params: list[tuple[str, str]] = [("cmd", part) for part in argv]
        params.append(("path", argv[0]))
        if cwd:
            params.append(("dir", cwd))
        for key, value in (env or {}).items():
            params.append(("env", f"{key}={value}"))
        if stdin is not None:
            params.append(("stdin", "true"))
        query = "&".join(f"{k}={_quote(v)}" for k, v in params)
        path = f"/v1/sprites/{name}/exec?{query}"

        started = time.perf_counter()
        client = await self._aclient()
        try:
            resp = await client.request(
                "POST",
                path,
                content=stdin,
                headers={**self._auth_headers(), "Content-Type": "application/octet-stream"},
                timeout=timeout or self._timeout,
            )
        except httpx.TimeoutException:
            return ExecResult(argv=argv, timed_out=True, duration_seconds=round(time.perf_counter() - started, 2))
        except httpx.HTTPError as exc:
            raise SpritesError(f"exec failed: {exc}") from exc
        if resp.status_code >= 400:
            raise SpritesError(f"exec HTTP {resp.status_code}: {resp.text[:300]!r}")

        framer = _ExecFramer()
        framer.feed(resp.content)
        return framer.result(argv, round(time.perf_counter() - started, 2))

    # -- filesystem -------------------------------------------------------------
    async def write_file(self, name: str, path: str, content: bytes, *, working_dir: str = "/") -> None:
        await self._request(
            "PUT",
            f"/v1/sprites/{name}/fs/write",
            params={"path": path, "workingDir": working_dir, "mkdir": "true"},
            content=content,
        )

    async def read_file(self, name: str, path: str, *, working_dir: str = "/", max_bytes: int | None = None) -> bytes:
        resp = await self._request(
            "GET",
            f"/v1/sprites/{name}/fs/read",
            params={"path": path, "workingDir": working_dir},
        )
        if resp.status_code == 404:
            raise SpritesError(f"file not found in sprite: {path}")
        content = resp.content
        if max_bytes is not None and len(content) > max_bytes:
            return content[:max_bytes]
        return content

    async def delete_path(self, name: str, path: str, *, working_dir: str = "/") -> None:
        await self._request(
            "DELETE",
            f"/v1/sprites/{name}/fs/delete",
            json={"path": path, "workingDir": working_dir, "recursive": False, "asRoot": False},
        )

    async def create_checkpoint(self, name: str, comment: str = "") -> str | None:
        """Snapshot the Sprite filesystem; returns the new checkpoint id.

        The API answers with an NDJSON event stream; the checkpoint id is not
        guaranteed to appear in it, so we diff the checkpoint list before and
        after creation and return the newest entry.
        """
        before = {c.id for c in await self.list_checkpoints(name)}
        payload = {"comment": comment} if comment else {}
        await self._request("POST", f"/v1/sprites/{name}/checkpoint", json=payload)
        after = await self.list_checkpoints(name)
        new = [c for c in after if c.id not in before]
        if new:
            return max(new, key=lambda c: c.create_time).id
        return after[0].id if after else None

    async def list_checkpoints(self, name: str) -> list[SpriteCheckpoint]:
        resp = await self._request("GET", f"/v1/sprites/{name}/checkpoints")
        items = resp.json()
        if isinstance(items, dict):
            items = items.get("checkpoints", items.get("data", []))
        return [
            SpriteCheckpoint(
                id=str(item.get("id", "")),
                create_time=str(item.get("create_time", "")),
                comment=item.get("comment"),
                history=item.get("history"),
            )
            for item in items or []
        ]

    async def get_checkpoint(self, name: str, checkpoint_id: str) -> SpriteCheckpoint | None:
        resp = await self._request(
            "GET", f"/v1/sprites/{name}/checkpoints/{_quote(checkpoint_id)}"
        )
        if resp.status_code == 404:
            return None
        data = resp.json()
        return SpriteCheckpoint(
            id=str(data.get("id", "")),
            create_time=str(data.get("create_time", "")),
            comment=data.get("comment"),
            history=data.get("history"),
        )

    async def set_url_auth(self, name: str, auth: str) -> None:
        """Set the Sprite URL auth mode: ``public`` or ``sprite`` (private)."""
        await self._request(
            "PUT", f"/v1/sprites/{name}", json={"url_settings": {"auth": auth}}
        )

    # -- services -------------------------------------------------------------
    # Sprite services are registered commands the platform restarts whenever
    # the Sprite wakes, so they survive hibernation - unlike bare `exec`
    # processes, which are killed when the Sprite sleeps.
    async def upsert_service(
        self,
        name: str,
        service_name: str,
        *,
        cmd: str,
        args: list[str] | None = None,
        env: dict[str, str] | None = None,
        http_port: int | None = None,
        cwd: str | None = None,
    ) -> None:
        """Create or update a Sprite service (PUT is idempotent)."""
        body: dict[str, Any] = {"cmd": cmd}
        if args:
            body["args"] = list(args)
        if env:
            body["env"] = dict(env)
        if http_port is not None:
            body["http_port"] = http_port
        if cwd:
            body["dir"] = cwd
        # The endpoint answers with an NDJSON event stream; the registration
        # itself is complete once the request returns.
        await self._request(
            "PUT",
            f"/v1/sprites/{name}/services/{_quote(service_name)}",
            json=body,
        )

    async def start_service(self, name: str, service_name: str) -> None:
        """Start a registered service (no-op-ish if already running)."""
        await self._request(
            "POST",
            f"/v1/sprites/{name}/services/{_quote(service_name)}/start",
        )

    async def list_services(self, name: str) -> list[dict[str, Any]]:
        """List configured services and their current state."""
        resp = await self._request("GET", f"/v1/sprites/{name}/services")
        data = resp.json()
        if isinstance(data, dict):
            data = data.get("services", [])
        return list(data or [])

    async def restore_checkpoint(self, name: str, checkpoint_id: str) -> None:
        """Roll the Sprite filesystem back to a checkpoint (destructive)."""
        await self._request(
            "POST", f"/v1/sprites/{name}/checkpoints/{_quote(checkpoint_id)}/restore"
        )

    async def push_directory(self, name: str, local_dir: str | Path, remote_dir: str) -> ExecResult:
        """Upload a local directory into the Sprite as a gzipped tarball.

        Streams the archive over exec's stdin (limit 10 MiB), so this is for
        source trees - not for multi-hundred-MB checkouts.
        """
        payload = _tar_gz(Path(local_dir))
        if len(payload) > 9 * 1024 * 1024:
            raise SpritesError(
                f"source tree is {len(payload) / 1e6:.1f} MiB compressed; "
                "push it via git clone inside the Sprite instead"
            )
        quoted_dir = shlex.quote(remote_dir)
        script = f"mkdir -p {quoted_dir} && tar -xzf - -C {quoted_dir} && echo PUSHED"
        return await self.exec(name, ["bash", "-c", script], stdin=payload, timeout=120)


def _quote(value: str) -> str:
    from urllib.parse import quote

    return quote(value, safe="")


_SKIP_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache",
    "work", ".mypy_cache", ".aws", ".ssh", ".devin",
}


def _is_sensitive_path(path: Path) -> bool:
    for part in path.parts:
        name = part.lower()
        if (
            name == ".sprite"
            or name == ".env"
            or name.startswith(".env.")
            or "credential" in name
            or "secret" in name
        ):
            return True
    return False


def _iter_pack_files(root: Path):
    for path in sorted(root.rglob("*")):
        if (
            any(part in _SKIP_DIRS for part in path.parts)
            or _is_sensitive_path(path)
            or path.suffix == ".pyc"
        ):
            continue
        if path.is_file():
            yield path


def _tar_gz(root: Path) -> bytes:
    """Pack ``root``'s *contents* into a gzip tarball in memory."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for path in _iter_pack_files(root):
            tar.add(path, arcname=path.relative_to(root).as_posix())
    return buf.getvalue()


def archive_fingerprint(root: str | Path) -> str:
    """Deterministic sha256 over the packable tree's paths and contents.

    Unlike hashing the tarball itself (gzip embeds a timestamp), this is
    stable across calls, so it can detect "source unchanged" pushes.
    """
    root = Path(root)
    digest = hashlib.sha256()
    for path in _iter_pack_files(root):
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


# Exec frame types (Sprites binary protocol; see @fly/sprites StreamID).
_FRAME_STDIN = 0x00
_FRAME_STDOUT = 0x01
_FRAME_STDERR = 0x02
_FRAME_EXIT = 0x03
_FRAME_STDIN_EOF = 0x04


class _ExecFramer:
    """Reassembles the Sprites exec frame stream.

    Frames are ``<type-byte><payload>`` with no length prefix; the exit frame
    ``0x03 <code>`` is always the last two bytes of the body. This ports the
    reference JS SDK's algorithm: each HTTP chunk is assumed to start a new
    frame, and the last two bytes of each chunk are held back because the exit
    frame may be split across reads.
    """

    def __init__(self) -> None:
        self._stream = _FRAME_STDOUT
        self._held = b""
        self._stdout = bytearray()
        self._stderr = bytearray()
        self.exit_code = -1

    def _emit(self, data: bytes) -> None:
        if not data:
            return
        if self._stream == _FRAME_STDOUT:
            self._stdout += data
        elif self._stream == _FRAME_STDERR:
            self._stderr += data

    def feed(self, value: bytes) -> None:
        if not value:
            return
        self._emit(self._held)
        self._held = b""
        frame_type = value[0]
        if frame_type == _FRAME_EXIT:
            if len(value) != 2:
                raise SpritesError(
                    f"invalid exec exit frame length {len(value) - 1}; "
                    "the server protocol requires preserved HTTP chunk boundaries"
                )
            self.exit_code = value[1]
            return
        if frame_type not in (_FRAME_STDOUT, _FRAME_STDERR):
            raise SpritesError(
                f"unsupported exec frame type 0x{frame_type:02x}; "
                "the server protocol requires preserved HTTP chunk boundaries"
            )
        self._stream = frame_type
        split = max(1, len(value) - 2)
        self._emit(value[1:split])
        self._held = value[split:]

    def result(self, argv: list[str], duration: float) -> ExecResult:
        if len(self._held) == 2 and self._held[0] == _FRAME_EXIT:
            self.exit_code = self._held[1]
        else:
            self._emit(self._held)
        stdout = bytes(self._stdout).decode("utf-8", errors="replace")
        stderr = bytes(self._stderr).decode("utf-8", errors="replace")
        return ExecResult(
            argv=argv,
            returncode=self.exit_code if self.exit_code >= 0 else None,
            stdout=stdout,
            stderr=stderr,
            duration_seconds=duration,
            raw=stdout,
        )


def build_sprites_client(settings: Any | None = None) -> SpritesClient:
    """Build a client from :class:`Settings` (or environment defaults)."""
    from .config import Settings

    settings = settings or Settings.from_env()
    token = settings.sprite_token or resolve_sprite_token()
    return SpritesClient(token=token, base_url=settings.sprites_api_base, timeout=settings.request_timeout * 3)
