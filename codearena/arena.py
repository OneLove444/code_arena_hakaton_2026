"""Public facade: register tasks/solutions, run a contest, emit a report."""

from __future__ import annotations

import inspect
import math
import multiprocessing as mp
import os
import random
import uuid
from statistics import median
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Callable

from . import complexity as complexity_mod  # noqa: F401
from . import generator as generator_mod  # noqa: F401
from . import ranking as ranking_mod  # noqa: F401
from .analysis.adaptive import AdaptiveTesting
from .analysis.benchmark import Benchmark
from .analysis.complexity import ComplexityAnalyzer
from .common.enums import Status
from .common.exceptions import InvalidReferenceError
from .common.models import CheckResult, ExecutionResult, Experiment, RunConfig, TestCase
from .core.plugins import Checker, Reporter
from .core.registry import Registry, _load_module
from .core.schemas import Schema
from .core.solution import Solution
from .core.task import Task
from .dashboard import render_console, save_html
from .dashboard import serve as serve_html
from .execution.executor import ProcessExecutor
from .execution.limits import ResourceLimits
from .generator import _normalize_generated
from .profiler import hotspot_report
from .ranking import apply_ranking, resolve_weights
from .registry import CounterExample, ProfilePoint, RunResult, SolutionResult
from .storage import RunStorage, Storage
from .testing.checker import CorrectnessChecker
from .testing.generator import TestGenerator
from .testing.properties import PropertyChecker
from .testing.shrinker import Shrinker
from .testing.strategies import PATTERNS


class Arena:
    def __init__(
        self, storage_path: str | Path = ".arena/history.db", *, storage: RunStorage | None = None
    ) -> None:
        self.registry = Registry()
        self._storage = storage
        self._storage_path = storage_path
        self.last_result: RunResult | None = None
        self.last_experiment: Experiment | None = None
        self._custom_metrics: list = []
        self._checkers: dict[str, Checker] = {}
        self._reporters: dict[str, Reporter] = {}
        self._named_generators: dict[str, Callable] = {}
        self._named_metrics: dict[str, Callable] = {}

    @property
    def storage(self) -> RunStorage:
        if self._storage is None:
            self._storage = Storage(self._storage_path)
        return self._storage

    @property
    def tasks(self) -> dict[str, Task]:
        return self.registry.tasks

    @property
    def solutions(self) -> dict[str, list[Solution]]:
        return self.registry._solutions

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------

    def task(
        self,
        fn: Callable | None = None,
        *,
        name: str | None = None,
        generator: Callable | None = None,
        input_schema: Schema | None = None,
        allow_mutation: bool = False,
    ):
        def decorator(func: Callable) -> Callable:
            func._codearena_kind = "task"  # type: ignore[attr-defined]
            func._codearena_name = name or func.__name__  # type: ignore[attr-defined]
            self.register_task(
                func,
                name=name,
                generator=generator,
                input_schema=input_schema,
                allow_mutation=allow_mutation,
            )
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

    def property(self, *, task: str):
        def decorator(func: Callable) -> Callable:
            spec = self.registry.get_task(task)
            spec.properties.append(PropertyChecker().adapt(func))
            return func

        return decorator

    def metric(self, *, name: str):
        def decorator(func: Callable) -> Callable:
            func._codearena_metric = name  # type: ignore[attr-defined]
            self._named_metrics[name] = func
            return func

        return decorator

    def generator(self, *, task: str | None = None, name: str | None = None):
        """Attach a `(size, rng) -> payload` generator to a task, or register a named one."""

        def decorator(func: Callable) -> Callable:
            if name:
                self._named_generators[name] = func
            if task:
                if task not in self.tasks:
                    raise KeyError(f"unknown task {task!r}")
                self.tasks[task].generator = func
            if task is None and name is None:
                raise TypeError("generator() requires task= or name=")
            return func

        return decorator

    def register_checker(self, name: str, checker: Checker) -> None:
        self._checkers[name] = checker

    def register_reporter(self, name: str, reporter: Reporter) -> None:
        self._reporters[name] = reporter

    def register_task(
        self,
        func: Callable,
        *,
        name: str | None = None,
        generator: Callable | None = None,
        input_schema: Schema | None = None,
        allow_mutation: bool = False,
        properties: list | None = None,
    ) -> Task:
        task_name = name or getattr(func, "_codearena_name", None) or func.__name__
        item = Task(
            name=task_name,
            reference=func,
            generator=generator,
            input_schema=input_schema,
            allow_mutation=allow_mutation,
            properties=list(properties or []),
        )
        return self.registry.register_task(item)

    def register_solution(
        self,
        func: Callable,
        task_name: str,
        *,
        name: str | None = None,
    ) -> Solution:
        sol_name = name or getattr(func, "_codearena_name", None) or func.__name__
        return self.registry.register_solution(Solution(id=sol_name, task=task_name, function=func))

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
                self.register_task(
                    task.func,
                    name=name,
                    generator=task.generator,
                    input_schema=task.input_schema,
                    allow_mutation=task.allow_mutation,
                    properties=list(task.properties),
                )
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
        sizes: Sequence[int] | None = None,
        timeout: float = 5.0,
        repeats: int = 3,
        seed: int = 42,
        cases_per_size: int = 3,
        weights: dict[str, float] | str | None = None,
        workers: int | None = None,
        store: bool = True,
        verbose: bool = True,
        profile_hotspots: bool = False,
        tests: int | None = None,
        adaptive: bool = False,
        memory_limit: int | None = None,
        checker: str | None = None,
        generator: str | None = None,
    ) -> RunResult:
        if hasattr(mp, "freeze_support"):
            mp.freeze_support()
        task_name = task or _single_key(self.tasks, "task")
        spec = self.registry.get_task(task_name)
        if generator is not None:
            spec = replace(spec, generator=self._named_generators[generator])
        selected_checker = self._checkers[checker] if checker is not None else CorrectnessChecker(spec)
        solutions = self.registry.solutions(task_name)
        if not solutions:
            raise RuntimeError(f"no solutions registered for {task_name!r}")

        sizes = list(sizes or [100, 1000, 10000])
        if tests is not None:
            cases_per_size = max(1, tests // max(len(sizes), 1))
        config = RunConfig(
            tests=cases_per_size * len(sizes),
            sizes=tuple(sizes),
            timeout=timeout,
            repeats=repeats,
            adaptive=adaptive,
            seed=seed,
            memory_limit=memory_limit,
            allow_mutation=spec.allow_mutation,
        )
        ResourceLimits.validate(config)

        if verbose:
            print(f"[arena] task={task_name} solutions={len(solutions)} sizes={sizes} seed={seed}")
            print("[arena] generating tests…")

        cases = _build_cases(spec, sizes, seed=seed, cases_per_size=cases_per_size)
        if verbose:
            print(f"[arena] {len(cases)} cases; checking correctness in isolated processes…")

        ref_by_id = _run_reference(spec, cases, config)
        problem = _invalid_reference_message(spec, cases, ref_by_id)
        if problem:
            if verbose:
                print(f"[arena] {problem}")
            raise InvalidReferenceError(problem)
        pool_workers = workers or min(len(solutions), os.cpu_count() or 2)
        evaluations: dict[str, _SolutionEval] = {}
        with ThreadPoolExecutor(max_workers=max(pool_workers, 1)) as pool:
            futures = {
                pool.submit(_evaluate_solution, sol, spec, cases, ref_by_id, config, selected_checker): sol.id
                for sol in solutions
            }
            for fut in as_completed(futures):
                sol_id = futures[fut]
                evaluations[sol_id] = fut.result()
                if verbose:
                    ev = evaluations[sol_id]
                    passed = sum(1 for c in ev.checks if c.status == Status.SUCCESS)
                    print(f"[arena] {sol_id}: {passed}/{len(ev.checks)}"
                          + (" ok" if ev.eligible else " FAIL"))
                    if ev.counterexample_text:
                        print(ev.counterexample_text)

        experiment = Experiment(
            id=uuid.uuid4().hex[:12],
            task=task_name,
            config=config,
            cases=cases,
            checks=[check for sol in solutions for check in evaluations[sol.id].checks],
            counterexamples={
                sol.id: evaluations[sol.id].counterexample
                for sol in solutions
                if evaluations[sol.id].counterexample is not None
            },
            counterexample_checks={
                sol.id: evaluations[sol.id].counterexample_check
                for sol in solutions
                if evaluations[sol.id].counterexample_check is not None
            },
        )

        # Same benchmark payloads for all eligible solutions. Keep their true category.
        profile_cases = (
            _build_cases(spec, list(dict.fromkeys(sizes)), seed=seed + 17, cases_per_size=1, cover_patterns=False)
            if any(ev.eligible for ev in evaluations.values()) else []
        )
        experiment.benchmark_cases = profile_cases
        for sol in solutions:
            ev = evaluations[sol.id]
            if not ev.eligible:
                continue
            if verbose:
                print(f"[arena] profiling {sol.id}…")
            samples = []
            pairs = []
            for case in profile_cases:
                bench = Benchmark().run(sol, deepcopy(case), config)
                if bench.status != Status.SUCCESS:
                    failed = ExecutionResult(case.id, sol.id, bench.status, error=bench.error)
                    check = CheckResult(failed, bench.status, reason=bench.error or bench.status.value)
                    ev.checks.append(check)
                    experiment.checks.append(check)
                    if not any(existing.id == case.id for existing in experiment.cases):
                        experiment.cases.append(case)
                    ev.error = check.reason
                    ev.timeout = bench.status == Status.TIME_LIMIT_EXCEEDED
                    ev.crashed = bench.status == Status.RUNTIME_ERROR
                    ev.eligible = False
                    break
                peak = bench.peak_memory
                if peak is not None and type(peak) is not int:
                    peak = int(round(peak)) if math.isfinite(peak) else None
                    bench = replace(bench, peak_memory=0 if peak is None else peak)
                experiment.benchmarks.append(bench)
                samples.append(bench)
                pairs.append((case, bench))
            if not ev.eligible:
                continue
            valid = [b for b in samples if math.isfinite(b.median_time)]
            if len(valid) >= 2:
                experiment.estimates.append(ComplexityAnalyzer().estimate(valid))
            if adaptive and pairs:
                worst = _adaptive_iteration(sol, spec, pairs, config, seed=seed)
                if worst is not None:
                    experiment.worst_cases[sol.id] = worst
            if profile_hotspots and profile_cases:
                case = profile_cases[0]
                try:
                    profile = Solution(sol.id, sol.task, partial(hotspot_report, sol.func))
                    payload = replace(case, args=(case.args, case.kwargs), kwargs={})
                    snapshot = ProcessExecutor().execute(profile, payload, config, allow_mutation=spec.allow_mutation)
                    ev.hotspots = snapshot.output if snapshot.status == Status.SUCCESS else snapshot.status.value
                except Exception as exc:
                    ev.hotspots = repr(exc)

        run = _experiment_to_run(
            experiment,
            solutions,
            evaluations,
            weights=resolve_weights(weights),
            extra_metrics=[*self._custom_metrics, *(
                _ExecutionMetric(name, fn, evaluations) for name, fn in self._named_metrics.items()
            )],
        )
        self.last_experiment = experiment
        self.last_result = run
        try:
            from .reporting.adapter import schema as experiment_schema

            run.extra["experiment"] = experiment_schema.dump_python(
                experiment, mode="json", fallback=repr
            )
        except Exception as exc:
            run.extra["experiment_error"] = repr(exc)
        if store:
            run_id = self.storage.save(run)
            run.extra["run_id"] = run_id
            if verbose:
                print(f"[arena] saved run #{run_id}")
        return run

    def report(
        self,
        result: RunResult | str | None = None,
        *,
        html: bool = True,
        path: str | Path | None = None,
        serve: bool = False,
        port: int = 8000,
        format: str | None = None,
    ) -> Path | str | None:
        if isinstance(result, str) and format is None:
            format = result
            result = None
        if format in self._reporters or format == "json":
            from .reporting.dashboard import JsonReporter

            experiment = self.last_experiment
            if result is not None and result is not self.last_result:
                from .reporting.views import experiment_of
                experiment = experiment_of(result)
                if experiment is None:
                    raise ValueError("Report requires the source experiment")
            if experiment is None:
                raise RuntimeError("nothing to report; call run() first")
            reporter = self._reporters.get(format, JsonReporter())
            return reporter.render(experiment)
        result = result or self.last_result
        if result is None:
            raise RuntimeError("nothing to report; call run() first")
        print()
        print(render_console(result))
        html_path = None
        if html or format == "html":
            html_path = save_html(result, path)
            print(f"HTML-отчёт: {html_path.resolve()}")
        if serve:
            serve_html(result, port=port, storage=self.storage)
        return html_path


class _ExecutionMetric:
    def __init__(self, name, function, evaluations):
        self.name = name
        self.function = function
        self.evaluations = evaluations

    def compute(self, solution):
        checks = self.evaluations[solution.name].checks
        return median(self.function(c.execution) for c in checks if c.status == Status.SUCCESS)


class _SolutionEval:
    __slots__ = (
        "checks",
        "eligible",
        "timeout",
        "crashed",
        "counterexample",
        "counterexample_check",
        "counterexample_text",
        "error",
        "hotspots",
        "cx",
    )

    def __init__(self) -> None:
        self.checks: list[CheckResult] = []
        self.eligible = False
        self.timeout = False
        self.crashed = False
        self.counterexample: TestCase | None = None
        self.counterexample_check: CheckResult | None = None
        self.counterexample_text: str | None = None
        self.error: str | None = None
        self.hotspots: str | None = None
        self.cx: CounterExample | None = None


def _single_key(mapping: dict, kind: str) -> str:
    if len(mapping) != 1:
        raise ValueError(f"specify {kind}=..., registered: {list(mapping)}")
    return next(iter(mapping))


def _build_cases(
    spec: Task, sizes: list[int], *, seed: int, cases_per_size: int,
    cover_patterns: bool = True,
) -> list[TestCase]:
    if spec.generator is not None:
        rng = random.Random(seed)
        cases: list[TestCase] = []
        for size in sizes:
            for _ in range(cases_per_size):
                case_seed = rng.getrandbits(64)
                args, kwargs = deepcopy(_normalize_generated(
                    spec.generator(size, random.Random(case_seed))
                ))
                lengths = [len(v) for v in [*args, *kwargs.values()]
                           if isinstance(v, (list, tuple, str, dict, bytes))]
                cases.append(
                    TestCase(
                        id=f"{spec.name}:{seed}:{len(cases)}",
                        args=args,
                        kwargs=kwargs,
                        category="random",
                        size=max(lengths, default=size),
                        seed=case_seed,
                    )
                )
        return cases
    generator = TestGenerator(spec, seed=seed)
    cases = [generator.generate(size) for size in sizes for _ in range(cases_per_size)]
    if not cover_patterns:
        return cases
    # Cover every pattern at least once so bugs like dropped duplicates are visible.
    seen = {case.category for case in cases}
    small = min(sizes) if sizes else 1
    for _ in PATTERNS:
        if seen.issuperset(PATTERNS):
            break
        extra = generator.generate(small)
        if extra.category not in seen:
            cases.append(extra)
            seen.add(extra.category)
    return cases


def _isolated(case: TestCase) -> TestCase:
    """Independent copy so the reference cannot mutate inputs seen by solutions."""
    return deepcopy(case)


def _adaptive_iteration(
    sol: Solution,
    spec: Task,
    pairs: list[tuple[TestCase, object]],
    config: RunConfig,
    *,
    seed: int,
) -> TestCase | None:
    """One hunt step: slowest same-size input → mutate at the same n → keep the slower."""
    hunter = AdaptiveTesting()
    target = max(case.size for case, _bench in pairs)
    hunt: list[tuple[TestCase, object]] = [
        (case, bench) for case, bench in pairs if case.size == target
    ]
    extras = _build_cases(
        spec, [target], seed=seed + 19, cases_per_size=2, cover_patterns=False
    )
    seen = {case.id for case, _bench in hunt}
    for case in extras:
        if case.id in seen:
            continue
        bench = Benchmark().run(sol, deepcopy(case), config)
        if bench.status != Status.SUCCESS or not math.isfinite(bench.median_time):
            continue
        hunt.append((case, bench))
        seen.add(case.id)
    selected = hunter.select(hunt, 1)
    if not selected:
        return None
    original = selected[0]
    original_time = next(bench.median_time for case, bench in hunt if case.id == original.id)
    mutant = hunter.mutate(original, seed + 97)
    if mutant.size != original.size:
        return original
    mutant_bench = Benchmark().run(sol, deepcopy(mutant), config)
    if (
        mutant_bench.status == Status.SUCCESS
        and math.isfinite(mutant_bench.median_time)
        and mutant_bench.median_time > original_time
    ):
        return mutant
    return original


def _run_reference(spec: Task, cases: list[TestCase], config: RunConfig) -> dict[str, ExecutionResult]:
    if spec.reference is None:
        return {}
    ref = Solution(id=f"{spec.name}__reference", task=spec.name, function=spec.reference)
    results = {}
    with ProcessExecutor().session(ref) as session:
        for case in cases:
            results[case.id] = session.execute(_isolated(case), config, allow_mutation=True)
    return results


def _invalid_reference_message(
    spec: Task, cases: list[TestCase], ref_by_id: dict[str, ExecutionResult]
) -> str | None:
    if spec.reference is None:
        return None
    for case in cases:
        result = ref_by_id.get(case.id)
        if result is None:
            return (
                f"Эталон не вернул результат для теста {case.id}. "
                "Эксперимент некорректен, рейтинг не строится."
            )
        if result.status != Status.SUCCESS:
            detail = result.error or result.status.value
            return (
                f"Эталон не выполнил тест {case.id} "
                f"(размер {case.size}, категория {case.category}): "
                f"{result.status.value}: {detail}. "
                "Эксперимент некорректен, рейтинг не строится."
            )
    return None


def _evaluate_solution(
    sol: Solution,
    spec: Task,
    cases: list[TestCase],
    ref_by_id: dict,
    config: RunConfig,
    checker: Checker,
) -> _SolutionEval:
    ev = _SolutionEval()
    first_failure: CheckResult | None = None
    first_case: TestCase | None = None
    executor = ProcessExecutor()
    with executor.session(sol) as session:
        for index, case in enumerate(cases):
            runs = []
            for _ in range(max(1, config.repeats)):
                run = session.execute(_isolated(case), config, allow_mutation=spec.allow_mutation)
                runs.append(run)
                if run.status in (Status.TIME_LIMIT_EXCEEDED, Status.MEMORY_LIMIT_EXCEEDED):
                    break
            result = executor.check_stability(runs)
            reference = ref_by_id.get(case.id)
            try:
                check = checker.check(case, result, reference)
            except ValueError as exc:
                # Checker refuses to score the solution; the whole contest is invalid.
                raise InvalidReferenceError(
                    f"Эталон некорректен на тесте {case.id}: {exc}. "
                    "Эксперимент некорректен, рейтинг не строится."
                ) from exc
            ev.checks.append(check)
            if check.status == Status.TIME_LIMIT_EXCEEDED:
                ev.timeout = True
            if check.status == Status.RUNTIME_ERROR:
                ev.crashed = True
            if check.status != Status.SUCCESS and first_failure is None:
                first_failure = check
                first_case = case
                ev.error = check.reason or result.error
            if check.status == Status.TIME_LIMIT_EXCEEDED:
                for leftover in cases[index + 1 :]:
                    skipped = replace(
                        result,
                        test_id=leftover.id,
                        status=Status.SKIPPED,
                        error="skipped after timeout",
                        output=None,
                    )
                    ev.checks.append(
                        CheckResult(skipped, Status.SKIPPED, None, "skipped after timeout")
                    )
                break

    ev.eligible = bool(ev.checks) and all(c.status == Status.SUCCESS for c in ev.checks)
    if first_failure is not None and first_case is not None:
        ev.counterexample, ev.cx, ev.counterexample_check = _shrink_failure(
            sol, spec, first_case, first_failure, config, checker
        )
        if ev.cx is not None:
            ev.counterexample_text = ev.cx.format()
    return ev


def _shrink_failure(
    sol: Solution,
    spec: Task,
    case: TestCase,
    failure: CheckResult,
    config: RunConfig,
    checker: Checker,
) -> tuple[TestCase, CounterExample, CheckResult]:
    wanted = failure.status

    def pack(candidate: TestCase, check: CheckResult):
        minimized = (candidate.args, candidate.kwargs) != (case.args, case.kwargs)
        cx = CounterExample(
            args=deepcopy(candidate.args), kwargs=deepcopy(candidate.kwargs),
            expected=check.expected, actual=check.execution.output,
            error=check.execution.error or (check.reason if check.status != Status.WRONG_ANSWER else None),
            original_size=case.size, minimized=minimized,
        )
        return candidate, cx, check

    # Limits and non-deterministic failures keep their original evidence.
    if wanted in (Status.TIME_LIMIT_EXCEEDED, Status.MEMORY_LIMIT_EXCEEDED, Status.NON_DETERMINISTIC):
        return pack(case, failure)

    ref = (
        Solution(id=f"{spec.name}__reference", task=spec.name, function=spec.reference)
        if spec.reference is not None else None
    )
    shrink_config = replace(config, repeats=1, adaptive=False)
    executor = ProcessExecutor()
    with executor.session(sol) as sol_session:
        ref_session = executor.session(ref) if ref is not None else None
        try:
            def check_candidate(candidate: TestCase) -> CheckResult | None:
                if spec.input_schema is not None:
                    values = [*candidate.args, *candidate.kwargs.values()]
                    if len(values) != 1 or not spec.input_schema.validate(values[0]):
                        return None
                try:
                    reference = None
                    if ref_session is not None:
                        reference = ref_session.execute(
                            _isolated(candidate), shrink_config, allow_mutation=True
                        )
                        if reference.status != Status.SUCCESS:
                            return None
                    actual = sol_session.execute(
                        _isolated(candidate), shrink_config, allow_mutation=spec.allow_mutation
                    )
                    return checker.check(candidate, actual, reference)
                except ValueError:
                    return None

            def fails(candidate: TestCase) -> bool:
                check = check_candidate(candidate)
                return check is not None and check.status == wanted

            shrunk = Shrinker(max_attempts=40).shrink(case, fails)
            # Recheck both outputs on precisely the reported payload. If a repeat
            # fails to reproduce the same status, do not mix old and new results.
            final_check = check_candidate(shrunk)
            if final_check is None or final_check.status != wanted:
                return pack(case, failure)
            return pack(shrunk, final_check)
        finally:
            if ref_session is not None:
                ref_session.close()


def _experiment_to_run(
    experiment: Experiment,
    solutions: list[Solution],
    evaluations: dict[str, _SolutionEval],
    *,
    weights: dict[str, float],
    extra_metrics: list | None,
) -> RunResult:
    from .reporting.adapter import profile_points, schema
    benches = {}
    for bench in experiment.benchmarks:
        benches.setdefault(bench.solution_id, []).append(bench)
    estimates = {item.solution_id: item for item in experiment.estimates}
    rows: list[SolutionResult] = []
    for sol in solutions:
        ev = evaluations[sol.id]
        passed = sum(1 for c in ev.checks if c.status == Status.SUCCESS)
        profile = profile_points(benches.get(sol.id, []))
        estimate = estimates.get(sol.id)
        eligible = ev.eligible and bool(profile)
        rows.append(
            SolutionResult(
                name=sol.id,
                passed=passed,
                total=len(ev.checks),
                timeout=ev.timeout,
                crashed=ev.crashed,
                error=ev.error,
                counterexample=ev.cx,
                profile=profile,
                complexity=None if estimate is None else estimate.model,
                complexity_scores={} if estimate is None else {estimate.model: estimate.error},
                eligible=eligible,
                hotspots=ev.hotspots,
                status=next((c.status for c in ev.checks if c.status != Status.SUCCESS), Status.SUCCESS if ev.eligible else None),
            )
        )
    run = RunResult(
        task=experiment.task,
        sizes=list(experiment.config.sizes),
        seed=experiment.config.seed,
        timeout=experiment.config.timeout,
        repeats=experiment.config.repeats,
        solutions=rows,
        weights=weights,
        extra={
            "experiment": schema.dump_python(
                experiment,
                mode="json",
                fallback=repr,
            ),
        },
    )
    apply_ranking(run, run.weights, extra_metrics=extra_metrics)
    return run
