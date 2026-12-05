"""ReuseCode - discover before you generate.

A reuse-first software engineering agent. Given a natural-language idea it
discovers existing open-source implementations, inspects them, evaluates their
suitability with evidence, and recommends USE / FORK / COMBINE / BUILD.
"""

__version__ = "0.1.0"

from .model_router import ROSTER as ROSTER
from .model_router import NimModel as NimModel
from .model_router import TaskType as TaskType
from .model_router import route_model as route_model
