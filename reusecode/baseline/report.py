"""Render the baseline experiment as ``BASELINE.md``.

Only measured values are printed. Where an arm produced no working result the
report says so rather than substituting a zero that reads like a saving.
"""

from __future__ import annotations

from .experiment import ExperimentResult

__all__ = ["render_experiment_markdown", "compact_summary"]

_HEADER = """# ReuseCode baseline experiment

This report compares two approaches on identical requirements:

- **from-scratch** - the control arm: an implementation written from an empty directory,
  with no discovery and no reuse.
- **reusecode** - the experimental arm: discover existing software, evaluate it, then
  fork and adapt the most suitable foundation.

Both arms are measured with the same procedure (the checkout's own test suite plus
priority-weighted feature coverage computed with the same evidence classifier). Every
number below is measured, not estimated.

> **Control arm note.** In a live run the from-scratch arm is an LLM writing new code.
> For offline, credential-free reproducibility this report uses the deterministic
> generator in `reusecode.baseline.from_scratch`. Its numbers are real *for that
> generator*; they are not a claim about any particular model. Swap in a model engine
> in `run_from_scratch` to measure the live control.

The primary metric is **time to a verified working result**.
"""


def _fmt(value: float | None, *, suffix: str = "", nd: int = 2) -> str:
    if value is None:
        return "n/a"
    return f"{value:.{nd}f}{suffix}"


def _yes_no(flag: bool) -> str:
    return "yes" if flag else "no"


def _row(label: str, fs: str, rc: str) -> str:
    return f"| {label} | {fs} | {rc} |"


def _comparison_block(result: ExperimentResult) -> str:
    fs = result.from_scratch
    rc = result.reusecode
    lines = [
        f"## {result.key}: {result.idea_title}",
        "",
        f"- **Idea:** {result.idea}",
        f"- **ReuseCode verdict:** {result.reusecode_verdict}"
        + (f" (foundation: {result.reusecode_foundation})" if result.reusecode_foundation else ""),
        "",
        "| Metric | from-scratch | reusecode |",
        "| --- | --- | --- |",
        _row("Input tokens", str(fs.input_tokens), str(rc.input_tokens)),
        _row("Output tokens", str(fs.output_tokens), str(rc.output_tokens)),
        _row("Wall-clock seconds", _fmt(fs.wall_clock_seconds), _fmt(rc.wall_clock_seconds)),
        _row("Lines written", str(fs.lines_of_code_written), str(rc.lines_of_code_written)),
        _row("Reused lines", str(fs.reused_lines_of_code), str(rc.reused_lines_of_code)),
        _row("Build success", _yes_no(fs.build_success), _yes_no(rc.build_success)),
        _row("Tests passed", str(fs.tests_passed), str(rc.tests_passed)),
        _row("Tests failed", str(fs.tests_failed), str(rc.tests_failed)),
        _row("Working result", _yes_no(fs.working_result), _yes_no(rc.working_result)),
        _row(
            "Feature coverage",
            _fmt(result.from_scratch_acceptance.feature_coverage_ratio, nd=2),
            _fmt(result.reusecode_acceptance.feature_coverage_ratio, nd=2),
        ),
        "",
    ]

    # Measured deltas only - and only when both arms reached a working result.
    if fs.working_result and rc.working_result:
        saved_lines = fs.lines_of_code_written - rc.lines_of_code_written
        lines.append(
            f"Measured: ReuseCode wrote **{saved_lines}** fewer lines "
            f"({fs.lines_of_code_written} -> {rc.lines_of_code_written}) while reaching a "
            f"verified working result, reusing {rc.reused_lines_of_code} existing lines."
        )
    elif rc.working_result:
        lines.append(
            "ReuseCode reached a verified working result; the control arm's result is recorded "
            "above for reference."
        )
    else:
        lines.append(
            "ReuseCode did **not** produce a working result for this idea (no suitable "
            "foundation was established) - reported honestly rather than papered over."
        )
    lines.append("")
    return "\n".join(lines)


def render_experiment_markdown(results: list[ExperimentResult]) -> str:
    """Render the full ``BASELINE.md`` document."""
    parts = [_HEADER]
    for result in results:
        parts.append(_comparison_block(result))
    return "\n".join(parts).rstrip() + "\n"


def compact_summary(results: list[ExperimentResult]) -> str:
    """A short console summary of the experiment."""
    lines = ["Baseline experiment (measured, offline control):"]
    for result in results:
        fs = result.from_scratch
        rc = result.reusecode
        lines.append(
            f"  {result.key:<18} verdict={result.reusecode_verdict:<18} "
            f"reusecode: {rc.lines_of_code_written} written / {rc.reused_lines_of_code} reused / "
            f"working={_yes_no(rc.working_result)}   "
            f"from-scratch: {fs.lines_of_code_written} written / working={_yes_no(fs.working_result)}"
        )
    return "\n".join(lines)
