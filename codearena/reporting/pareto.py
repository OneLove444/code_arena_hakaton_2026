from ..common.models import Experiment
from .adapter import as_run


class ParetoAnalyzer:
    def front(self, experiment: Experiment, size: int, category: str) -> set[str]:
        return frontier(as_run(experiment, category), size)


def frontier(run, size=None) -> set[str]:
    points = {}
    for row in run.solutions:
        if not row.eligible:
            continue
        if size is None:
            points[row.name] = (max(row.profile, key=lambda p: p.size).time_ms, row.peak_memory_kb)
        else:
            for point in row.profile:
                if point.size == size:
                    points[row.name] = (point.time_ms, point.memory_kb)
    return {
        name
        for name, (time, memory) in points.items()
        if not any(
            t <= time and m <= memory and (t < time or m < memory) for t, m in points.values()
        )
    }
