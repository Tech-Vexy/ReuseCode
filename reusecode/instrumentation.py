"""Lightweight run instrumentation.

The plan warns that metrics "must be populated by instrumentation, not assumed
to be automatically captured by the schemas". These helpers do exactly that:
they accumulate measured values (token usage when an LLM is involved, wall
clock time, files changed) so the schemas are filled with real numbers - or
left at zero when nothing was measured, which is itself an honest signal.
"""

from __future__ import annotations

import time
from contextlib import contextmanager

__all__ = ["UsageTracker", "Stopwatch"]


class UsageTracker:
    """Accumulates model token usage and cost across a run."""

    def __init__(self) -> None:
        self.input_tokens = 0
        self.output_tokens = 0
        self.api_cost: float | None = None
        self.calls = 0

    def add(self, usage: object) -> None:
        """Record a pydantic-ai ``Usage`` object (or any object with the fields)."""
        self.calls += 1
        self.input_tokens += int(getattr(usage, "request_tokens", 0) or getattr(usage, "input_tokens", 0) or 0)
        self.output_tokens += int(getattr(usage, "response_tokens", 0) or getattr(usage, "output_tokens", 0) or 0)
        cost = getattr(usage, "total_cost", None)
        if cost:
            self.api_cost = (self.api_cost or 0.0) + float(cost)

    def add_usage(self, input_tokens: int, output_tokens: int, api_cost: float | None = None) -> None:
        self.calls += 1
        self.input_tokens += int(input_tokens)
        self.output_tokens += int(output_tokens)
        if api_cost is not None:
            self.api_cost = (self.api_cost or 0.0) + float(api_cost)

    def as_dict(self) -> dict[str, float | int | None]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "api_cost": self.api_cost,
            "model_calls": self.calls,
        }


class Stopwatch:
    """Context manager measuring wall-clock seconds."""

    def __init__(self) -> None:
        self.elapsed = 0.0
        self._start = 0.0

    def __enter__(self) -> "Stopwatch":
        self._start = time.perf_counter()
        return self

    def __exit__(self, *exc: object) -> None:
        self.elapsed = time.perf_counter() - self._start

    @contextmanager
    def section(self):
        with Stopwatch() as watch:
            yield watch
