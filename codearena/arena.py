"""Public facade: register tasks/solutions, run a contest, emit a report."""

from __future__ import annotations

import importlib.util
import inspect
import multiprocessing as mp
import sys
from pathlib import Path
from typing import Callable

from . import complexity as complexity_mod  # noqa: F401  (plugin side-effect free)
from . import generator as generator_mod  # noqa: F401  registers generator plugins
from . import ranking as ranking_mod  # noqa: F401  registers metric plugins
from .complexity import estimate_complexity
from .dashboard import render_console, save_html, serve as serve_html
from .executor import Case, check_solutions_parallel
from .generator import generate_cases, generate_payload_for_size
from .profiler import hotspot_report, profile_solution
from .ranking import apply_ranking, resolve_weights
from .registry import (
    CounterExample,
    RunResult,
    Solution,
    SolutionResult,
    Task,
    signatures_compatible,
)
from .shrinker import shrink_counterexample
from .storage import RunStorage, Storage


class Arena:
    def __init__(
        self, storage_path: str | Path = ".arena/history.db", *, storage: RunStorage | None = None
    ) -> None:
        self.tasks: dict[str, Task] = {}
        self.solutions: dict[str, list[Solution]] = {}
        self._storage = storage
        self._storage_path = storage_path
        self.last_result: RunResult | None = None
        self._custom_metrics: list = []

    @property
    def storage(self) -> RunStorage:
        if self._storage is None:
            self._storage = Storage(self._storage_path)
        return self._storage

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------

    def task(self, fn: Callable | None = None, *, name: str | None = None, generator: Callable | None = None):
        def decorator(func: Callable) -> Callable:
            func._codearena_kind = "task"  # type: ignore[attr-defined]
            func._codearena_name = name or func.__name__  # type: ignore[attr-defined]
            self.register_task(func, name=name, generator=generator)
            return func

        if fn is not None:
            return decorator(fn)
        return decorator

    def solution(self, *, task: str, name: str | None = None):
        def decorator(func: Callable) -> Callable:
            func._codearena_kind = "solution"  # type: ignore[attr-defined]
            func._codearena_task = task  # type: ignore[attr-defined]
            func._codearena_name = name or func.__name__  # type: ignore[attr-defined]
            self.register_solution(func, task_name=task, name=name)
            return func

        return decorator

    def generator(self, *, task: str):
        """Attach a custom `(size, rng) -> args/kwargs` generator to a task."""

        def decorator(func: Callable) -> Callable:
            if task not in self.tasks:
                raise KeyError(f"unknown task {task!r}")
            self.tasks[task].generator = func
            return func

        return decorator

    def register_task(
        self,
        func: Callable,
        *,
        name: str | None = None,
        generator: Callable | None = None,
    ) -> Task:
        task_name = name or getattr(func, "_codearena_name", None) or func.__name__
        item = Task(name=task_name, func=func, generator=generator)
        self.tasks[task_name] = item
        self.solutions.setdefault(task_name, [])
        return item

    def register_solution(
        self,
        func: Callable,
        task_name: str,
        *,
        name: str | None = None,
    ) -> Solution:
        if task_name not in self.tasks:
            raise KeyError(f"unknown task {task_name!r}; register the task first")
        ok, reason = signatures_compatible(self.tasks[task_name].func, func)
        if not ok:
            raise TypeError(reason)
        sol_name = name or getattr(func, "_codearena_name", None) or func.__name__
        item = Solution(name=sol_name, func=func, task_name=task_name)
        bucket = self.solutions.setdefault(task_name, [])
        bucket[:] = [s for s in bucket if s.name != sol_name]
        bucket.append(item)
        return item

    def add_metric(self, metric) -> None:
        self._custom_metrics.append(metric)

    def discover(self, path: str | Path) -> int:
        """Import Python files under `path` and pick up tagged callables / Arena instances."""
        root = Path(path)
        files = [root] if root.is_file() else sorted(root.rglob("*.py"))
        found = 0
        for file in files:
            if file.name.startswith("_"):
                continue
            module = _load_module(file)
            for _, obj in inspect.getmembers(module):
                if isinstance(obj, Arena) and obj is not self:
                    found += self._merge(obj)
                    continue
                if not callable(obj):
                    continue
                kind = getattr(obj, "_codearena_kind", None)
                if kind == "task" and obj not in {t.func for t in self.tasks.values()}:
                    self.register_task(obj)
                    found += 1
                elif kind == "solution":
                    task_name = getattr(obj, "_codearena_task")
                    if task_name not in self.tasks:
                        continue
                    names = {s.name for s in self.solutions.get(task_name, [])}
                    sol_name = getattr(obj, "_codearena_name", obj.__name__)
                    if sol_name not in names:
                        self.register_solution(obj, task_name)
                        found += 1
        return found

    def _merge(self, other: "Arena") -> int:
        n = 0
        for name, task in other.tasks.items():
            if name not in self.tasks:
                self.register_task(task.func, name=name, generator=task.generator)
                n += 1
        for task_name, sols in other.solutions.items():
            if task_name not in self.tasks:
                continue
            existing = {s.name for s in self.solutions.get(task_name, [])}
            for sol in sols:
                if sol.name not in existing:
                    self.register_solution(sol.func, task_name, name=sol.name)
                    n += 1
        return n

    # ------------------------------------------------------------------
    # Contest
    # ------------------------------------------------------------------

    def run(
        self,
        task: str | None = None,
        sizes: list[int] | None = None,
        timeout: float = 5.0,
        repeats: int = 3,
        seed: int = 42,
        cases_per_size: int = 3,
        weights: dict[str, float] | str | None = None,
        workers: int | None = None,
        store: bool = True,
        verbose: bool = True,
        profile_hotspots: bool = False,
    ) -> RunResult:
        if hasattr(mp, "freeze_support"):
            mp.freeze_support()
        task_name = task or _single_key(self.tasks, "task")
        if task_name not in self.tasks:
            raise KeyError(f"unknown task {task_name!r}")
        sizes = sizes or [100, 1000, 10000]
        spec = self.tasks[task_name]
        solutions = list(self.solutions.get(task_name, []))
        if not solutions:
            raise RuntimeError(f"no solutions registered for {task_name!r}")

        if verbose:
            print(f"[arena] task={task_name} solutions={len(solutions)} sizes={sizes} seed={seed}")
            print("[arena] generating tests…")

        cases = generate_cases(
            spec,
            sizes=sizes,
            seed=seed,
            cases_per_size=cases_per_size,
            include_edges=True,
        )
        if verbose:
            print(f"[arena] {len(cases)} cases; checking correctness in isolated processes…")

        jobs = [(sol.name, sol.func, cases) for sol in solutions]
        checks = check_solutions_parallel(jobs, timeout=timeout, max_workers=workers)
        check_by_name = {c.name: c for c in checks}

        results: list[SolutionResult] = []
        payloads = [
            (n, *generate_payload_for_size(spec, n, seed=seed + 1))
            for n in sizes
        ]

        for sol in solutions:
            check = check_by_name[sol.name]
            failure = check.first_failure
            eligible = failure is None and not check.timeout
            item = SolutionResult(
                name=sol.name,
                passed=check.passed,
                total=check.total,
                timeout=check.timeout,
                crashed=check.crashed,
                eligible=eligible,
            )
            if failure is not None:
                case, exec_res = failure.case, failure.result
                item.error = exec_res.error
                if verbose:
                    print(f"[arena] {sol.name}: FAIL {check.passed}/{check.total}")
                if check.timeout:
                    item.counterexample = CounterExample(
                        args=case.args,
                        kwargs=case.kwargs,
                        expected=case.expected,
                        actual=exec_res.value,
                        error=exec_res.error or "timeout",
                        original_size=case.size,
                        minimized=False,
                    )
                else:
                    item.counterexample = shrink_counterexample(
                        solution=sol.func,
                        reference=spec.func,
                        args=case.args,
                        kwargs=case.kwargs,
                        expected=case.expected,
                        actual=exec_res.value,
                        error=exec_res.error,
                        original_size=case.size,
                        timeout=min(timeout, 2.0),
                    )
                if verbose and item.counterexample:
                    print(item.counterexample.format())
            elif verbose:
                print(f"[arena] {sol.name}: {check.passed}/{check.total} ok")

            if eligible:
                if verbose:
                    print(f"[arena] profiling {sol.name}…")
                item.profile = profile_solution(
                    sol.func,
                    payloads,
                    timeout=timeout,
                    repeats=repeats,
                )
                label, scores = estimate_complexity(item.profile)
                item.complexity = label
                item.complexity_scores = scores
                if profile_hotspots and sizes:
                    size, args, kwargs = payloads[0]
                    try:
                        item.hotspots = hotspot_report(sol.func, args, kwargs)
                    except Exception as exc:
                        item.hotspots = repr(exc)
            results.append(item)

        run = RunResult(
            task=task_name,
            sizes=list(sizes),
            seed=seed,
            timeout=timeout,
            repeats=repeats,
            solutions=results,
            weights=resolve_weights(weights),
        )
        apply_ranking(run, run.weights, extra_metrics=self._custom_metrics)
        self.last_result = run
        if store:
            run_id = self.storage.save(run)
            run.extra["run_id"] = run_id
            if verbose:
                print(f"[arena] saved run #{run_id}")
        return run

    def report(
        self,
        result: RunResult | None = None,
        *,
        html: bool = True,
        path: str | Path | None = None,
        serve: bool = False,
        port: int = 8000,
    ) -> Path | None:
        result = result or self.last_result
        if result is None:
            raise RuntimeError("nothing to report; call run() first")
        print()
        print(render_console(result))
        html_path = None
        if html:
            html_path = save_html(result, path)
            print(f"HTML-отчёт: {html_path.resolve()}")
        if serve:
            serve_html(result, port=port, storage=self.storage)
        return html_path


def _single_key(mapping: dict, kind: str) -> str:
    if len(mapping) != 1:
        raise ValueError(f"specify {kind}=..., registered: {list(mapping)}")
    return next(iter(mapping))


def _load_module(file: Path):
    name = f"codearena_disc_{file.stem}_{abs(hash(file.resolve())) % 10**8}"
    spec = importlib.util.spec_from_file_location(name, file)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot import {file}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module
