"""Stage 7 - execution: cloning, running and adapting a selected foundation.

All subprocess use goes through :mod:`reusecode.execution.runner`, which
enforces an allow-list, timeouts and a restricted environment. Repository
content is untrusted: install scripts are scanned before any command runs.
"""

from .cloning import CloneResult, clone_repository, get_head_sha, materialize_fixture
from .runner import CommandPolicy, CommandResult, UnsafeCommandError, run_command

__all__ = [
    "CommandPolicy",
    "CommandResult",
    "UnsafeCommandError",
    "run_command",
    "CloneResult",
    "clone_repository",
    "get_head_sha",
    "materialize_fixture",
]
