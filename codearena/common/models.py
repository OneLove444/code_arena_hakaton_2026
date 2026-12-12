"""All times in seconds, memory in bytes. Missing measurements use None."""

from collections.abc import Callable
from dataclasses import dataclass, field

from .enums import Status

Algorithm = Callable[..., object]
# Properties receive the original case and the solution output.
Predicate = Callable[["TestCase", object], bool]


@dataclass
class RunConfig:
    tests: int = 100
    sizes: tuple[int, ...] = (100, 1000, 10000)
    timeout: float = 3.0
    repeats: int = 5
    adaptive: bool = False
    seed: int = 0
    memory_limit: int | None = None
    allow_mutation: bool = False


@dataclass
class TestCase:
    id: str
    args: tuple[object, ...]
    kwargs: dict[str, object]
    category: str
    size: int
    seed: int


@dataclass
class ExecutionResult:
    test_id: str
    solution_id: str
    status: Status
    output: object = None
    error: str | None = None
    duration: float | None = None
    peak_memory: int | None = None
    stdout: str = ""
    mutated: bool = False
    traceback: str | None = None


@dataclass
class CheckResult:
    execution: ExecutionResult
    status: Status
    expected: object = None
    reason: str | None = None


@dataclass
class BenchmarkResult:
    solution_id: str
    size: int
    category: str
    median_time: float
    peak_memory: int
    repeats: int
    status: Status = Status.SUCCESS
    error: str | None = None
    test_id: str | None = None
    seed: int | None = None


@dataclass
class ComplexityEstimate:
    solution_id: str
    category: str
    model: str
    error: float


@dataclass
class Experiment:
    id: str
    task: str
    config: RunConfig
    cases: list[TestCase] = field(default_factory=list)
    checks: list[CheckResult] = field(default_factory=list)
    benchmarks: list[BenchmarkResult] = field(default_factory=list)
    estimates: list[ComplexityEstimate] = field(default_factory=list)
    counterexamples: dict[str, TestCase] = field(default_factory=dict)
    worst_cases: dict[str, TestCase] = field(default_factory=dict)
    # Separate evidence for the minimized inputs; original checks remain intact.
    counterexample_checks: dict[str, CheckResult] = field(default_factory=dict)
    benchmark_cases: list[TestCase] = field(default_factory=list)
