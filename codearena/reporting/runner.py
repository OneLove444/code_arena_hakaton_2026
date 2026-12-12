import ast
import inspect
import json
import os
import signal
import subprocess
import sys
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory

from ..arena import Arena
from ..common.models import RunConfig
from ..execution.limits import ResourceLimits
from ..storage import export_json, import_json


def execution_options(form):
    raw = form.get("memory_mib", "").strip()
    try:
        memory = int(raw) * 1024**2 if raw else None
    except ValueError:
        raise ValueError("Введите целое число МиБ для лимита памяти.") from None
    ResourceLimits.validate(RunConfig(memory_limit=memory))
    return {"allow_mutation": form.get("allow_mutation") == "on", "memory_limit": memory}


def settings(form):
    task = form["task"].strip()
    if not task or len(task) > 80:
        raise ValueError("Введите название задачи до 80 символов.")
    try:
        sizes = sorted({int(n) for n in form["sizes"].replace(",", " ").split()})
        timeout = float(form["timeout"])
        speed = int(form["speed"]) / 100
        repeats = int(form["repeats"])
        cases = int(form["cases"])
        seed = int(form["seed"])
    except ValueError:
        raise ValueError("Проверьте числовые параметры и размеры входа.") from None
    if not sizes or len(sizes) > 12 or sizes[0] < 1 or sizes[-1] > 100000:
        raise ValueError("Укажите до 12 размеров от 1 до 100 000.")
    if not (
        0.1 <= timeout <= 30
        and 0 <= speed <= 1
        and 1 <= repeats <= 20
        and 1 <= cases <= 100
        and 0 <= seed < 2**32
    ):
        raise ValueError("Параметры запуска вне допустимых границ.")
    return dict(
        task=task,
        sizes=sizes,
        timeout=timeout,
        repeats=repeats,
        seed=seed,
        cases_per_size=cases,
        adaptive=form.get("adaptive") == "on",
        weights={"time": speed, "memory": 1 - speed},
        **execution_options(form),
    )


def run_files(form, files):
    options = settings(form)
    uploads = [f for f in files.getlist("solutions") if f.filename]
    code = form.get("candidate", "")
    if not uploads and not code.strip():
        raise ValueError("Введите решение или выберите файл .py.")
    if len(uploads) > 12:
        raise ValueError("Можно выбрать до 12 файлов.")
    reference = files.get("reference")
    with TemporaryDirectory() as folder:
        root = Path(folder)
        modules = {}
        if reference and reference.filename:
            modules["arena_reference"] = reference
        elif form.get("source", "").strip():
            (root / "arena_reference.py").write_text(form["source"], encoding="utf-8")
        else:
            raise ValueError("Введите эталон или выберите файл.")
        for i, upload in enumerate(uploads):
            modules[f"candidate_{i}"] = upload
        for name, upload in modules.items():
            if not upload.filename.lower().endswith(".py"):
                raise ValueError("Нужны файлы Python с расширением .py.")
            upload.save(root / f"{name}.py")
        options["files"] = {name: upload.filename for name, upload in modules.items()}
        if code.strip():
            (root / "candidate_editor.py").write_text(code, encoding="utf-8")
            options["files"]["candidate_editor"] = "Редактор решений"
        (root / "options.json").write_text(json.dumps(options))
        command = [sys.executable, "-m", "codearena.reporting.runner"]
        env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[2]))
        with subprocess.Popen(
            command,
            cwd=root,
            env=env,
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ) as process:
            try:
                process.wait(timeout=180)
            except subprocess.TimeoutExpired:
                if os.name == "posix":
                    os.killpg(process.pid, signal.SIGKILL)
                else:
                    process.kill()
                raise ValueError("Превышен общий лимит 180 с. Уменьшите объём тестов.") from None
        if (root / "error.txt").exists():
            raise ValueError((root / "error.txt").read_text(encoding="utf-8"))
        if process.returncode or not (root / "result.json").exists():
            raise ValueError("Запуск прерван. Проверьте код и зависимости решений.")
        return import_json((root / "result.json").read_bytes())


def functions(module_name, kind):
    tree = ast.parse(Path(f"{module_name}.py").read_bytes())
    names = set()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            if node.name in names:
                raise ValueError(f"Функция {node.name} объявлена дважды.")
            names.add(node.name)
    module = import_module(module_name)
    local = [
        f for f in vars(module).values() if inspect.isfunction(f) and f.__module__ == module_name
    ]
    marked = [f for f in local if getattr(f, "_codearena_kind", None) == kind]
    return marked or [f for f in local if not f.__name__.startswith("_")]


def main():
    options = json.loads(Path("options.json").read_text())
    files = options.pop("files")
    arena = Arena()
    task = options["task"]
    current = files.pop("arena_reference", "Эталон")
    try:
        refs = functions("arena_reference", "task")
        if len(refs) != 1:
            raise ValueError("Нужна одна открытая функция эталона.")
        arena.register_task(refs[0], name=task, allow_mutation=options.pop("allow_mutation"))
        for module, current in files.items():
            candidates = functions(module, "solution")
            if not candidates:
                raise ValueError("Нет открытых функций решения.")
            for func in candidates:
                name = getattr(func, "_codearena_name", func.__name__)
                if any(s.name == name for s in arena.solutions[task]):
                    raise ValueError(f"Имя {name} повторяется. Переименуйте функцию.")
                if len(arena.solutions[task]) >= 12:
                    raise ValueError("За один запуск можно сравнить до 12 решений суммарно.")
                arena.register_solution(func, task, name=name)
        current = "Эксперимент"
        run = arena.run(**options, store=False, verbose=False)
        run.extra["cases_per_size"] = options["cases_per_size"]
        Path("result.json").write_text(export_json(run), encoding="utf-8")
    except Exception as exc:
        Path("error.txt").write_text(
            f"{current} · {type(exc).__name__}: {exc}"[:1000], encoding="utf-8"
        )


if __name__ == "__main__":
    main()
