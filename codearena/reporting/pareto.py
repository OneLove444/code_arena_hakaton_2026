from ..common.enums import Status
from ..common.models import Experiment


class ParetoAnalyzer:
    def front(self, experiment: Experiment, size: int, category: str) -> set[str]:
        failed = {c.execution.solution_id for c in experiment.checks if c.status != Status.SUCCESS}
        points = {
            b.solution_id: (b.median_time, b.peak_memory)
            for b in experiment.benchmarks
            if b.size == size and b.category == category and b.solution_id not in failed
        }
        return {
            name
            for name, (time, memory) in points.items()
            if not any(
                t <= time and m <= memory and (t < time or m < memory) for t, m in points.values()
            )
        }
