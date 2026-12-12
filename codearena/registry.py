"""Task/solution registration, signature checks, and the plugin metaclass."""

from __future__ import annotations

import inspect
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, get_args, get_origin, get_type_hints


# ---------------------------------------------------------------------------
# Plugin metaclass - custom metrics and generators register themselves
# ---------------------------------------------------------------------------

class PluginMeta(type):
    """Collects concrete plugin classes into a kind-indexed registry."""

    _registry: dict[str, list[type]] = {}

    def __new__(mcs, name: str, bases: tuple, namespace: dict[str, Any]):
        cls = super().__new__(mcs, name, bases, namespace)
        kind = getattr(cls, "plugin_kind", "")
        plugin_name = getattr(cls, "name", "")
        if kind and plugin_name:
            PluginMeta._registry.setdefault(kind, [])
            existing = PluginMeta._registry[kind]
            if cls not in existing:
                existing.append(cls)
        return cls

    @classmethod
    def plugins(mcs, kind: str) -> list[type]:
        return list(mcs._registry.get(kind, []))

    @classmethod
    def reset(mcs) -> None:
        mcs._registry.clear()


class Plugin(metaclass=PluginMeta):
    """Base class for CodeArena plugins."""

    plugin_kind: str = ""
    name: str = ""


class MetricPlugin(Plugin):
    """Produces a numeric score for a solution (lower is better)."""

    plugin_kind = "metric"
    weight: float = 1.0

    def compute(self, solution_result: "SolutionResult") -> float:
        raise NotImplementedError


class GeneratorPlugin(Plugin):
    """Builds random / edge values for a given type annotation."""

    plugin_kind = "generator"

    def can_handle(self, annotation: Any) -> bool:
        raise NotImplementedError

    def generate(self, annotation: Any, size: int, rng: Any, *, edge: bool = False) -> Any:
        raise NotImplementedError

    def edge_cases(self, annotation: Any, size: int, rng: Any) -> list[Any]:
        return [self.generate(annotation, size, rng, edge=True)]


# ---------------------------------------------------------------------------
# Function markers (used by Arena.discover)
# ---------------------------------------------------------------------------

def task(fn: Callable | None = None, *, name: str | None = None):
    """Mark a function as a reference task without binding it to an Arena."""

    def decorator(func: Callable) -> Callable:
        func._codearena_kind = "task"  # type: ignore[attr-defined]
        func._codearena_name = name or func.__name__  # type: ignore[attr-defined]
        return func

    if fn is not None:
        return decorator(fn)
    return decorator


def solution(*, task: str, name: str | None = None):
    """Mark a function as a solution for later discovery."""

    def decorator(func: Callable) -> Callable:
        func._codearena_kind = "solution"  # type: ignore[attr-defined]
        func._codearena_task = task  # type: ignore[attr-defined]
        func._codearena_name = name or func.__name__  # type: ignore[attr-defined]
        return func

    return decorator


# ---------------------------------------------------------------------------
# Signature analysis
# ---------------------------------------------------------------------------

def _param_kind_ok(task_p: inspect.Parameter, sol_p: inspect.Parameter) -> bool:
    return True


def function_hints(fn: Callable) -> dict[str, Any]:
    """Resolve annotations, including postponed (`from __future__ import annotations`)."""
    try:
        return get_type_hints(fn)
    except Exception:
        return {
            name: param.annotation
            for name, param in inspect.signature(fn).parameters.items()
            if param.annotation is not inspect.Parameter.empty
        }


def _normalize_annotation(annotation: Any) -> Any:
    if annotation is inspect.Parameter.empty or annotation is None:
        return inspect.Parameter.empty
    if isinstance(annotation, str):
        text = annotation.replace(" ", "")
        builtins = {
            "int": int,
            "float": float,
            "bool": bool,
            "str": str,
            "bytes": bytes,
            "list": list,
            "dict": dict,
            "tuple": tuple,
            "list[int]": list[int],
            "list[str]": list[str],
            "list[float]": list[float],
            "dict[str,int]": dict[str, int],
            "Optional[int]": int | None,
            "int|None": int | None,
        }
        if text in builtins:
            return builtins[text]
        if text.startswith("list["):
            return list[int]
        if text.startswith("dict["):
            return dict[str, int]
        return annotation
    return annotation


def annotations_compatible(task_ann: Any, sol_ann: Any) -> bool:
    task_ann = _normalize_annotation(task_ann)
    sol_ann = _normalize_annotation(sol_ann)
    if task_ann is inspect.Parameter.empty or sol_ann is inspect.Parameter.empty:
        return True
    if task_ann is Any or sol_ann is Any:
        return True
    if task_ann == sol_ann:
        return True
    t_origin = get_origin(task_ann) or task_ann
    s_origin = get_origin(sol_ann) or sol_ann
    if t_origin != s_origin:
        return False
    t_args, s_args = get_args(task_ann), get_args(sol_ann)
    if not t_args or not s_args:
        return True
    return t_args == s_args


def signatures_compatible(task_fn: Callable, solution_fn: Callable) -> tuple[bool, str]:
    """Return (ok, reason). Solutions may add extra args only if they have defaults."""
    t_sig = inspect.signature(task_fn)
    s_sig = inspect.signature(solution_fn)

    t_params = [
        p
        for p in t_sig.parameters.values()
        if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)
    ]
    s_params = [
        p
        for p in s_sig.parameters.values()
        if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)
    ]

    s_has_varargs = any(p.kind == p.VAR_POSITIONAL for p in s_sig.parameters.values())
    s_has_varkw = any(p.kind == p.VAR_KEYWORD for p in s_sig.parameters.values())

    t_required = [p for p in t_params if p.default is inspect.Parameter.empty]
    s_required = [p for p in s_params if p.default is inspect.Parameter.empty]

    if len(s_required) > len(t_params) and not s_has_varargs:
        return False, (
            f"solution {solution_fn.__name__!r} requires {len(s_required)} arguments, "
            f"task {task_fn.__name__!r} provides {len(t_params)}"
        )

    if not s_has_varargs and len(s_params) < len(t_required):
        return False, (
            f"solution {solution_fn.__name__!r} accepts {len(s_params)} arguments, "
            f"task {task_fn.__name__!r} needs {len(t_required)}"
        )

    t_hints = function_hints(task_fn)
    s_hints = function_hints(solution_fn)
    for tp, sp in zip(t_params, s_params):
        if not _param_kind_ok(tp, sp):
            return False, f"incompatible parameter kinds: {tp.name} vs {sp.name}"
        t_ann = t_hints.get(tp.name, tp.annotation)
        s_ann = s_hints.get(sp.name, sp.annotation)
        if not annotations_compatible(t_ann, s_ann):
            t_name = getattr(t_ann, "__name__", str(t_ann))
            s_name = getattr(s_ann, "__name__", str(s_ann))
            return False, (
                f"annotation mismatch for {tp.name}: task has {t_name}, "
                f"solution has {s_name}"
            )

    if len(s_required) > len(t_required) and not s_has_varargs and not s_has_varkw:
        extra = s_required[len(t_required):]
        extra_names = [p.name for p in extra]
        return False, f"solution has extra required parameters: {extra_names}"

    return True, "ok"


def describe_signature(fn: Callable) -> str:
    return str(inspect.signature(fn))


# ---------------------------------------------------------------------------
# Domain objects
# ---------------------------------------------------------------------------

@dataclass
class Task:
    name: str
    func: Callable
    signature: inspect.Signature = field(init=False)
    generator: Callable | None = None

    def __post_init__(self) -> None:
        self.signature = inspect.signature(self.func)


@dataclass
class Solution:
    name: str
    func: Callable
    task_name: str


@dataclass
class CounterExample:
    args: tuple
    kwargs: dict
    expected: Any
    actual: Any
    error: str | None
    original_size: int
    minimized: bool = False

    def format(self) -> str:
        payload = _fmt_payload(self.args, self.kwargs)
        lines = [
            f"Минимизированный контрпример: {payload}" if self.minimized
            else f"Контрпример: {payload}",
            f"Ожидалось: {self.expected!r}",
        ]
        if self.error:
            lines.append(f"Ошибка: {self.error}")
        else:
            lines.append(f"Получено:  {self.actual!r}")
        return "\n".join(lines)


@dataclass
class ProfilePoint:
    size: int
    time_ms: float
    memory_kb: float


@dataclass
class SolutionResult:
    name: str
    passed: int
    total: int
    timeout: bool = False
    crashed: bool = False
    error: str | None = None
    counterexample: CounterExample | None = None
    profile: list[ProfilePoint] = field(default_factory=list)
    complexity: str | None = None
    complexity_scores: dict[str, float] = field(default_factory=dict)
    rank: int | None = None
    score: float | None = None
    eligible: bool = False
    hotspots: str | None = None

    @property
    def tests_label(self) -> str:
        return f"{self.passed}/{self.total}"

    @property
    def median_time_ms(self) -> float | None:
        if not self.profile:
            return None
        times = sorted(p.time_ms for p in self.profile)
        mid = len(times) // 2
        if len(times) % 2:
            return times[mid]
        return (times[mid - 1] + times[mid]) / 2

    @property
    def peak_memory_kb(self) -> float | None:
        if not self.profile:
            return None
        return max(p.memory_kb for p in self.profile)


@dataclass
class RunResult:
    task: str
    sizes: list[int]
    seed: int
    timeout: float
    repeats: int
    solutions: list[SolutionResult]
    weights: dict[str, float]
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    extra: dict[str, Any] = field(default_factory=dict)


def _fmt_payload(args: tuple, kwargs: dict) -> str:
    if not kwargs and len(args) == 1:
        return repr(args[0])
    parts = [repr(a) for a in args]
    parts.extend(f"{k}={v!r}" for k, v in kwargs.items())
    return ", ".join(parts)


def to_jsonable(obj: Any) -> Any:
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(x) for x in obj]
    if isinstance(obj, dict):
        return {str(k): to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, CounterExample):
        return {
            "args": to_jsonable(obj.args),
            "kwargs": to_jsonable(obj.kwargs),
            "expected": to_jsonable(obj.expected),
            "actual": to_jsonable(obj.actual),
            "error": obj.error,
            "original_size": obj.original_size,
            "minimized": obj.minimized,
            "formatted": obj.format(),
        }
    if isinstance(obj, ProfilePoint):
        return {"size": obj.size, "time_ms": obj.time_ms, "memory_kb": obj.memory_kb}
    if isinstance(obj, SolutionResult):
        return {
            "name": obj.name,
            "passed": obj.passed,
            "total": obj.total,
            "timeout": obj.timeout,
            "crashed": obj.crashed,
            "error": obj.error,
            "counterexample": to_jsonable(obj.counterexample),
            "profile": [to_jsonable(p) for p in obj.profile],
            "complexity": obj.complexity,
            "complexity_scores": obj.complexity_scores,
            "rank": obj.rank,
            "score": obj.score,
            "eligible": obj.eligible,
            "hotspots": obj.hotspots,
            "median_time_ms": obj.median_time_ms,
            "peak_memory_kb": obj.peak_memory_kb,
            "tests_label": obj.tests_label,
        }
    if isinstance(obj, RunResult):
        return {
            "task": obj.task,
            "timestamp": obj.timestamp,
            "sizes": obj.sizes,
            "seed": obj.seed,
            "timeout": obj.timeout,
            "repeats": obj.repeats,
            "weights": obj.weights,
            "solutions": [to_jsonable(s) for s in obj.solutions],
            "extra": to_jsonable(obj.extra),
        }
    return repr(obj)
