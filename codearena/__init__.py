"""CodeArena — framework for algorithm contests."""

from .arena import Arena
from .registry import solution, task

__all__ = ["Arena", "task", "solution"]
__version__ = "0.1.0"
