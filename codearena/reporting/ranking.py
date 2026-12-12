from collections import defaultdict
from statistics import median

from ..common.enums import Status
from ..common.models import Experiment
from ..core.plugins import Metric


class Ranking:
    def rank(self, experiment: Experiment, metric: Metric) -> list[str]:
        """Lower median wins. A failed check excludes the solution."""
        values = defaultdict(list)
        failed = set()
        for check in experiment.checks:
            name = check.execution.solution_id
            if check.status == Status.SUCCESS:
                values[name].append(metric.calculate(check.execution))
            else:
                failed.add(name)
        return sorted(values.keys() - failed, key=lambda name: (median(values[name]), name))
