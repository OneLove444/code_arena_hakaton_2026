import json
import math
from collections import defaultdict
from statistics import median

from pydantic import TypeAdapter

from ..common.enums import Status
from ..common.models import Experiment
from ..ranking import apply_ranking
from ..registry import CounterExample, ProfilePoint, RunResult, SolutionResult

schema = TypeAdapter(Experiment)


def read_experiment(data: dict) -> Experiment:
    """Restore missing non-finite measurements after a JSON round trip."""
    for sample in data.get("benchmarks", []):
        peak = sample["peak_memory"]
        if isinstance(peak, float) and peak.is_integer():
            sample["peak_memory"] = int(peak)
    for collection, field in (("benchmarks", "median_time"), ("estimates", "error")):
        for record in data.get(collection, []):
            if record[field] is None:
                record[field] = math.inf
    return schema.validate_json(json.dumps(data), strict=True)


def valid_sample(b):
    return (
        b.status == Status.SUCCESS
        and b.repeats > 0
        and 0 <= b.median_time < math.inf
        and b.peak_memory >= 0
    )

def profile_points(samples):
    grouped = defaultdict(list)

    for sample in samples:
        if valid_sample(sample):
            grouped[sample.size].append(sample)

    return [
        ProfilePoint(
            size=size,
            time_ms=median(b.median_time for b in group) * 1000,
            memory_kb=max(b.peak_memory for b in group) / 1024,
        )
        for size, group in sorted(grouped.items())
    ]

def as_run(experiment: Experiment, category: str = "") -> RunResult:
    """One row per solution. Use median time and peak bytes per input size."""
    checks = defaultdict(list)
    for check in experiment.checks:
        checks[check.execution.solution_id].append(check)

    profiles = defaultdict(lambda: defaultdict(list))
    invalid = {}
    required = {
        (case.category, case.size)
        for case in experiment.benchmark_cases
        if not category or case.category == category
    }
    for b in experiment.benchmarks:
        if not valid_sample(b):
            invalid[b.solution_id] = b
        if not category or b.category == category:
            required.add((b.category, b.size))
            if valid_sample(b):
                profiles[b.solution_id][b.size].append(b)
    rows = []
    for name in dict.fromkeys([*checks, *profiles, *invalid]):
        failures = [c for c in checks[name] if c.status != Status.SUCCESS]
        total = len(checks[name])
        samples = [
            sample
            for group in profiles[name].values()
            for sample in group
        ]

        points = profile_points(samples)

        measured = {
            (sample.category, sample.size)
            for sample in samples
        }
        models = {
            e.model
            for e in experiment.estimates
            if e.solution_id == name and (not category or e.category == category)
        }
        row = SolutionResult(
            name,
            total - len(failures),
            total,
            profile=points,
            complexity=next(iter(models)) if len(models) == 1 else None,
            eligible=bool(
                total and points and not failures and name not in invalid and measured == required
            ),
        )
        if failures:
            case = experiment.counterexamples.get(name)
            failed = next(
                (f for f in failures if case and f.execution.test_id == case.id), failures[0]
            )
            row.status = failed.status
            row.timeout = failed.status == Status.TIME_LIMIT_EXCEEDED
            row.crashed = failed.status == Status.RUNTIME_ERROR
            row.error = failed.reason or failed.execution.error or failed.status.value
            if case and case.id == failed.execution.test_id:
                original = next((c for c in experiment.cases if c.id == case.id), None)
                evidence = experiment.counterexample_checks.get(name)
                # Old reports lack minimized evidence. Use the original check
                # only if the original payload is exactly the same.
                if evidence is None and original == case:
                    evidence = failed
                if (
                    evidence is not None
                    and evidence.execution.test_id == case.id
                    and evidence.execution.solution_id == name
                    and evidence.status == failed.status
                ):
                    row.counterexample = CounterExample(
                        case.args,
                        case.kwargs,
                        evidence.expected,
                        evidence.execution.output,
                        evidence.execution.error,
                        original.size if original is not None else case.size,
                        original is not None
                        and (original.args, original.kwargs) != (case.args, case.kwargs),
                    )
        elif name in invalid:
            sample = invalid[name]
            row.status = sample.status if sample.status != Status.SUCCESS else None
            row.error = sample.error or "Не удалось измерить время и память"
            row.timeout = row.status == Status.TIME_LIMIT_EXCEEDED
            row.crashed = row.status == Status.RUNTIME_ERROR
        elif row.eligible:
            row.status = Status.SUCCESS
        else:
            row.error = "Недостаточно проверок или замеров для сравнения"
        rows.append(row)
    cfg = experiment.config
    run = RunResult(
        experiment.task,
        list(cfg.sizes),
        cfg.seed,
        cfg.timeout,
        cfg.repeats,
        rows,
        {},
        extra={
            "experiment": schema.dump_python(
                experiment,
                mode="json",
                fallback=repr,
            ),
            "category": category,
        },
    )
    return apply_ranking(run, "default")
