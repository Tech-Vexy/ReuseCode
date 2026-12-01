"""Baseline experiment: compare a from-scratch implementation with ReuseCode.

The plan (section 11) requires an experiment that measures whether reuse-first
development actually improves engineering efficiency, using *identical*
requirements, model configuration, environment and acceptance procedure for both
arms, and reporting only measured values - never estimates.

This package provides:

* :mod:`reusecode.baseline.from_scratch` - the deterministic offline *control*.
* :mod:`reusecode.baseline.experiment` - the orchestrator that runs both arms.
* :mod:`reusecode.baseline.report` - the ``BASELINE.md`` renderer.
"""

from .experiment import SAMPLE_IDEAS, ExperimentResult, run_all, run_experiment
from .report import render_experiment_markdown

__all__ = [
    "ExperimentResult",
    "run_experiment",
    "run_all",
    "render_experiment_markdown",
    "SAMPLE_IDEAS",
]
