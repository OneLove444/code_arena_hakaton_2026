# Smart Testing — participant 2

Implements the contracts in `codearena/testing/` from PR #4 (merged to `main`). Does not modify `codearena/arena.py`, `common`, `core`, `execution`, `analysis` or `reporting`.

## Run

From the repository root:

```bash
python3 -m unittest discover -s tests -p test_smart_testing_contracts.py -v
python3 -m examples.smart_testing_contract_demo
python3 -m pytest
```

The first two commands can run independently of the unfinished core. The last is the full repository suite (not verified by the author of this patch).

## Contracts

- `TestGenerator(task, seed).generate(size)` returns exactly one `common.models.TestCase`. Identical master seed, task and call sequence yield identical cases. The category cycles independently for each requested size: random, sorted, reversed, duplicates, constant, nearly_sorted, boundary. Run at least seven calls per size to see every category. Boundary values may have a different actual size. Case IDs are unique within one generator; `case.seed` records an individual case seed. `case.size` is the maximum top-level container length for type-driven input, or the actual array length for a schema. Scalar-only cases retain the requested size.
- `Array` and `Integer` are supported, including nested arrays. Schema bounds are validated locally because `Schema.validate()` was a stub in the inspected main branch. Nested arrays use a small inner size unless schema minima demand more. Annotation generation supports `int`, `float`, `bool`, `str` and lists (including nested lists); required positional and keyword-only arguments are generated, optional parameters keep defaults. Without a reference, a schema is required; one schema describes one argument. Domain-specific constraints on multiple inputs require an agreed custom generator. Boundary samples are not exhaustive.
- `CorrectnessChecker(task).check(case, result, reference)` consumes already-executed results, preserves the original `ExecutionResult`, and handles all shared statuses. `SUCCESS` means correct output/properties and no prohibited mutation. Numerical comparisons use tolerance 1e-9; sequences and dictionaries are compared recursively, with lists and tuples considered equivalent. A missing required or unsuccessful reference raises `ValueError`: the shared enum lacks `INVALID_REFERENCE`. The caller should report an invalid test/run, not penalize the algorithm. Properties receive independent copies; false/exception means `WRONG_ANSWER` with the property name and reason. A property can be adapted with `PropertyChecker().adapt(fn)` from `(input, output)` or `(case, output)`; multi-argument properties use the latter (first argument named `case`/`test_case` or annotated `TestCase`).
- `Shrinker().shrink(case, fails)` uses a bounded greedy deletion/simplification algorithm (200 candidate checks by default, plus initial check). `fails` must reject invalid inputs and reproduce the same failure status/category. For runtime errors it should also preserve exception type if needed. Execution and timeouts are the caller's responsibility. The returned case retains the original ID, category and seed and updates size; the caller must rerun the reference and solution on the minimized input before reporting expected/actual. This avoids mixing the original output with a minimized input in HTML. Not globally minimal. `attempts` and `budget_exhausted` are available after shrinking.

## Integration note

The public `codearena.Arena` currently uses the older root-level modules and returns `RunResult`; `core.arena.Arena` is a stub returning `Experiment` by contract. This patch implements the new testing package only. The core owner needs to call this package when wiring `Experiment`. The offline HTML mock remains unchanged. It is not a full integration with the live engine.
