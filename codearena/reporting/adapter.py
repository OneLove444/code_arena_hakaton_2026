from collections import defaultdict

from pydantic import TypeAdapter

from ..common.enums import Status
from ..common.models import Experiment
from ..ranking import apply_ranking
from ..registry import CounterExample, ProfilePoint, RunResult, SolutionResult

schema = TypeAdapter(Experiment)


def as_run(experiment: Experiment) -> RunResult:
    """Convert seconds and bytes into the dashboard's milliseconds and KiB."""
    checks = defaultdict(list)
    for check in experiment.checks:
        checks[check.execution.solution_id].append(check)

    profiles = defaultdict(list)
    for b in experiment.benchmarks:
        profiles[b.solution_id, b.category].append(
            ProfilePoint(b.size, b.median_time * 1000, b.peak_memory / 1024)
        )
    estimates = {(e.solution_id, e.category): e.model for e in experiment.estimates}
    measured = {name for name, category in profiles}
    for name in checks.keys() - measured:
        profiles[name, ""] = []

    categories = {category for _, category in profiles if category}
    rows = []
    for (name, category), points in profiles.items():
        failures = [c for c in checks[name] if c.status != Status.SUCCESS]
        total = len(checks[name])
        label = f"{name} / {category}" if category and len(categories) > 1 else name
        row = SolutionResult(
            label,
            total - len(failures),
            total,
            profile=points,
            complexity=estimates.get((name, category)),
            eligible=bool(total and points and not failures),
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
                if (evidence is not None and evidence.execution.test_id == case.id
                        and evidence.execution.solution_id == name
                        and evidence.status == failed.status):
                    row.counterexample = CounterExample(
                        case.args,
                        case.kwargs,
                        evidence.expected,
                        evidence.execution.output,
                        evidence.execution.error,
                        original.size if original is not None else case.size,
                        original is not None and (original.args, original.kwargs) != (case.args, case.kwargs),
                    )
        elif row.eligible:
            row.status = Status.SUCCESS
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
        extra={"experiment": schema.dump_python(experiment, mode="json", fallback=repr)},
    )
    return apply_ranking(run, "default")
