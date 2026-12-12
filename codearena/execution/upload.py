"""Execute a single trusted Python source file using the normal process watchdog."""

import json
import runpy
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

from ..common.models import ExecutionResult, RunConfig, TestCase
from ..core.solution import Solution
from .executor import ProcessExecutor


def _invoke_file(path, entrypoint, /, *args, **kwargs):
    # Both module initialization and the call take place inside the worker.
    namespace = runpy.run_path(path)
    function = namespace.get(entrypoint)
    if not callable(function):
        raise ValueError(f"Функция {entrypoint} не найдена")
    output = function(*args, **kwargs)
    # The upload form accepts and displays JSON values.
    return json.loads(json.dumps(output, allow_nan=False))


def execute_file(
    source: bytes, entrypoint: str, case: TestCase, config: RunConfig
) -> ExecutionResult:
    if not entrypoint.isidentifier():
        raise ValueError("Укажите имя функции Python.")
    with TemporaryDirectory(prefix="codearena-upload-") as directory:
        path = Path(directory) / "solution.py"
        path.write_bytes(source)
        solution = Solution(entrypoint, "upload", partial(_invoke_file, str(path), entrypoint))
        return ProcessExecutor().execute(solution, case, config)
