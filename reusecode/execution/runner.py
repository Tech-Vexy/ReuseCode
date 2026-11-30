"""Bounded, policy-checked subprocess execution.

Rules that make executing repository code defensible:

* Commands are passed as an argument list - ``shell=True`` is never used.
* An allow-list restricts which executables may run.
* Every command has a timeout and runs with a minimal environment.
* Install/build scripts are *scanned* for obviously dangerous patterns before
  they are run; a scan result is surfaced to the agent, never auto-approved.

This is deliberately conservative. It is not a security boundary against a
determined attacker (that requires container/VM isolation), so ReuseCode also
never executes anything during discovery or inspection - only during the
explicit implementation stage.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from pydantic import BaseModel, Field

__all__ = [
    "CommandResult",
    "CommandPolicy",
    "UnsafeCommandError",
    "run_command",
    "scan_for_dangers",
    "has_executable",
]

DEFAULT_ALLOWLIST = frozenset(
    {
        "python", "python3", "pytest", "pip", "uv", "pip3",
        "node", "npm", "npx", "yarn", "pnpm",
        "go", "cargo", "rustc", "make",
        "bundle", "composer", "php",
    }
)

_DANGEROUS_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"curl[^\n|]*\|\s*(?:ba)?sh", "pipes a remote script directly into a shell"),
    (r"wget[^\n|]*\|\s*(?:ba)?sh", "pipes a remote script directly into a shell"),
    (r"rm\s+-rf\s+[/~]", "recursive delete outside the project"),
    (r"\bsudo\b", "requires elevated privileges"),
    (r"chmod\s+777", "sets world-writable permissions"),
    (r":\(\)\s*\{.*\};:", "fork bomb pattern"),
    (r"/dev/(?:tcp|udp)/", "opens a raw network socket"),
)


class UnsafeCommandError(RuntimeError):
    """Raised when a command violates the execution policy."""


class CommandResult(BaseModel):
    args: list[str]
    cwd: str
    returncode: int | None = None
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    duration_seconds: float = 0.0
    allowed: bool = True
    policy_note: str = ""

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out


class CommandPolicy(BaseModel):
    allowlist: frozenset[str] = Field(default_factory=lambda: DEFAULT_ALLOWLIST)
    timeout: float = 180.0
    max_output_bytes: int = 40_000
    extra_env: dict[str, str] = Field(default_factory=dict)

    def check(self, args: list[str]) -> None:
        if not args:
            raise UnsafeCommandError("empty command")
        exe = Path(args[0]).name
        # Accept the interpreter used to run ReuseCode itself (e.g. python3.14)
        # as long as it is a Python interpreter.
        if exe not in self.allowlist and not exe.startswith("python"):
            raise UnsafeCommandError(
                f"'{exe}' is not in the execution allow-list {sorted(self.allowlist)}"
            )
        for arg in args:
            if any(ch in arg for ch in (";", "&&", "||", "`", "$(", "\n")):
                raise UnsafeCommandError(f"argument contains shell control characters: {arg!r}")


def scan_for_dangers(text: str) -> list[str]:
    """Return human-readable warnings for suspicious script content."""
    warnings: list[str] = []
    for pattern, description in _DANGEROUS_PATTERNS:
        if re.search(pattern, text):
            warnings.append(description)
    return warnings


def run_command(
    args: list[str],
    cwd: str | Path,
    *,
    policy: CommandPolicy | None = None,
    timeout: float | None = None,
) -> CommandResult:
    """Run a command under the execution policy."""
    policy = policy or CommandPolicy()
    cwd = Path(cwd)
    limit = timeout if timeout is not None else policy.timeout

    try:
        policy.check(args)
    except UnsafeCommandError as exc:
        return CommandResult(args=args, cwd=str(cwd), allowed=False, policy_note=str(exc))

    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.environ.get("HOME", str(cwd)),
        "LANG": "C.UTF-8",
        "CI": "true",
        "PIP_NO_INPUT": "1",
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
    }
    env.update(policy.extra_env)

    started = time.perf_counter()
    try:
        proc = subprocess.run(
            args,
            cwd=str(cwd),
            env=env,
            capture_output=True,
            text=True,
            timeout=limit,
            check=False,
        )
        duration = time.perf_counter() - started
        return CommandResult(
            args=args,
            cwd=str(cwd),
            returncode=proc.returncode,
            stdout=proc.stdout[-policy.max_output_bytes :],
            stderr=proc.stderr[-policy.max_output_bytes :],
            duration_seconds=round(duration, 2),
        )
    except subprocess.TimeoutExpired as exc:
        duration = time.perf_counter() - started

        def _decode(value: object) -> str:
            if isinstance(value, bytes):
                return value.decode("utf-8", "replace")
            if isinstance(value, str):
                return value
            return ""

        return CommandResult(
            args=args,
            cwd=str(cwd),
            returncode=None,
            stdout=_decode(exc.stdout),
            stderr=_decode(exc.stderr),
            timed_out=True,
            duration_seconds=round(duration, 2),
            policy_note=f"timed out after {limit}s",
        )


def has_executable(name: str) -> bool:
    return shutil.which(name) is not None
