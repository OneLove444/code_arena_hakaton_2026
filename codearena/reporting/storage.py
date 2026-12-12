from pathlib import Path

from ..common.models import Experiment
from ..storage import RunStorage, Storage
from .adapter import as_run, read_experiment


class ExperimentStorage:
    def __init__(self, storage: RunStorage) -> None:
        self.store = storage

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
        for info in self.store.list_runs(task, limit=-1):
            data = self.store.load(info["id"]).extra.get("experiment")
            if data:
                yield read_experiment(data)


class SQLiteStorage(ExperimentStorage):
    def __init__(self, path: Path) -> None:
        super().__init__(Storage(path))
