from ..common.models import Experiment


class RegressionDetector:
    def compare(self, previous: Experiment, current: Experiment) -> list[str]:
        if (
            previous.task != current.task
            or previous.config != current.config
            or previous.cases != current.cases
            or previous.benchmark_cases != current.benchmark_cases
        ):
            raise ValueError("Разные задачи, параметры или тесты")
        baseline = {(b.solution_id, b.category, b.size, b.repeats): b for b in previous.benchmarks}
        changes = []
        for b in current.benchmarks:
            old = baseline.get((b.solution_id, b.category, b.size, b.repeats))
            if old is None:
                continue
            for metric, label in [("median_time", "время"), ("peak_memory", "память")]:
                before, after = getattr(old, metric), getattr(b, metric)
                if after > before:
                    delta = f"+{after / before - 1:.1%}" if before else f"0 → {after}"
                    changes.append(f"{b.solution_id} ({b.category}, n={b.size}): {label} {delta}")
        return changes
