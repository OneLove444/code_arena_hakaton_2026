from __future__ import annotations

import importlib.util
import inspect
import sys
from pathlib import Path

from ..common.models import Algorithm
from ..registry import signatures_compatible
from .solution import Solution
from .task import Task


class Registry:
    """Single store for tasks and solutions used by Arena."""

    def __init__(self) -> None:
        self.tasks: dict[str, Task] = {}
        self._solutions: dict[str, list[Solution]] = {}

    def register_task(self, task: Task) -> Task:
        self.tasks[task.name] = task
        self._solutions.setdefault(task.name, [])
        return task

    def register_solution(self, solution: Solution) -> Solution:
        task = self.get_task(solution.task)
        self.validate_signature(task, solution.function)
        bucket = self._solutions.setdefault(solution.task, [])
        bucket[:] = [item for item in bucket if item.id != solution.id]
        bucket.append(solution)
        return solution

    def get_task(self, name: str) -> Task:
        if name not in self.tasks:
            raise KeyError(f"unknown task {name!r}")
        return self.tasks[name]

    def solutions(self, task: str) -> list[Solution]:
        self.get_task(task)
        return list(self._solutions.get(task, []))

    def validate_signature(self, task: Task, function: Algorithm) -> None:
        if task.reference is None or function is None:
            return
        ok, reason = signatures_compatible(task.reference, function)
        if not ok:
            raise TypeError(reason)

    def discover(self, directory: Path) -> list[Solution]:
        root = Path(directory)
        files = [root] if root.is_file() else sorted(root.rglob("*.py"))
        found: list[Solution] = []
        for file in files:
            if file.name.startswith("_"):
                continue
            module = _load_module(file)
            for _, obj in inspect.getmembers(module):
                if not callable(obj) or getattr(obj, "_codearena_kind", None) != "solution":
                    continue
                task_name = getattr(obj, "_codearena_task")
                if task_name not in self.tasks:
                    continue
                sol_name = getattr(obj, "_codearena_name", obj.__name__)
                if sol_name in {item.id for item in self._solutions.get(task_name, [])}:
                    continue
                found.append(
                    self.register_solution(Solution(id=sol_name, task=task_name, function=obj))
                )
        return found


def _load_module(file: Path):
    name = f"codearena_disc_{file.stem}_{abs(hash(file.resolve())) % 10**8}"
    spec = importlib.util.spec_from_file_location(name, file.resolve())
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot import {file}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module
