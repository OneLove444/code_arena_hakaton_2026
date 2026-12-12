"""CodeArena - framework for algorithm contests."""

from .arena import Arena
from .core.schemas import Array, Integer
from .registry import solution, task

__all__ = ["Arena", "task", "solution", "Array", "Integer"]
__version__ = "0.1.0"
