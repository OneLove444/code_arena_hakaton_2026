from __future__ import annotations

from codearena.registry import PluginMeta, signatures_compatible, task, solution


def ref(data: list[int]) -> list[int]:
    return sorted(data)


def ok_sol(data: list[int]) -> list[int]:
    return list(data)


def extra_required(data: list[int], flag: bool) -> list[int]:
    return data


def extra_optional(data: list[int], flag: bool = True) -> list[int]:
    return data


def mismatch(data: str) -> str:
    return data


def test_signatures_compatible_same():
    ok, reason = signatures_compatible(ref, ok_sol)
    assert ok, reason


def test_signatures_reject_extra_required():
    ok, reason = signatures_compatible(ref, extra_required)
    assert not ok
    assert "extra required" in reason or "requires" in reason


def test_signatures_allow_defaults():
    ok, reason = signatures_compatible(ref, extra_optional)
    assert ok, reason


def test_signatures_annotation_mismatch():
    ok, _ = signatures_compatible(ref, mismatch)
    assert not ok


def test_markers():
    @task
    def t(x: int) -> int:
        return x

    @solution(task="t")
    def s(x: int) -> int:
        return x

    assert t._codearena_kind == "task"
    assert s._codearena_kind == "solution"
    assert s._codearena_task == "t"


def test_plugin_registry_has_builtins():
    from codearena import generator, ranking  # noqa: F401

    gens = {cls.name for cls in PluginMeta.plugins("generator")}
    mets = {cls.name for cls in PluginMeta.plugins("metric")}
    assert "list" in gens
    assert "int" in gens
    assert "time" in mets
    assert "memory" in mets
