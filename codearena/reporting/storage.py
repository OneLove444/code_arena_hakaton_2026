import json
from pathlib import Path

from ..common.models import Experiment
from ..storage import Storage
from .adapter import as_run, schema


class SQLiteStorage:
    def __init__(self, path: Path) -> None:
        self.store = Storage(path)

    def save(self, experiment: Experiment) -> None:
        self.store.save(as_run(experiment))

    def load(self, experiment_id: str) -> Experiment:
        for experiment in self._experiments(None):
            if experiment.id == experiment_id:
                return experiment
        raise KeyError(experiment_id)

    def history(self, task: str) -> list[Experiment]:
        return list(self._experiments(task))

    def _experiments(self, task):
        with self.store._connect() as conn:
            rows = conn.execute(
                "SELECT results_json FROM runs WHERE (? IS NULL OR task_name=?) ORDER BY id DESC",
                (task, task),
            )
            for row in rows:
                data = json.loads(row[0]).get("extra", {}).get("experiment")
                if data:
                    yield schema.validate_python(data)
