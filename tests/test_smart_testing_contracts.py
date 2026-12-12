import inspect
import unittest
from collections import Counter

from codearena.common.enums import Status
from codearena.common.models import ExecutionResult, TestCase
from codearena.core.plugins import Checker, Generator
from codearena.core.schemas import Array, Integer
from codearena.core.task import Task
from codearena.testing.checker import CorrectnessChecker
from codearena.testing.generator import TestGenerator as CaseGenerator
from codearena.testing.properties import PropertyChecker
from codearena.testing.shrinker import Shrinker
from codearena.testing.strategies import RandomStrategy, BoundaryStrategy, SchemaStrategy


def sorting(data: list[int]):
    return sorted(data)


def result(case, output=None, status=Status.SUCCESS, **kwargs):
    return ExecutionResult(case.id, 'algorithm', status, output, **kwargs)


class GeneratorTests(unittest.TestCase):
    def test_contract(self):
        self.assertEqual(inspect.signature(Generator.generate), inspect.signature(CaseGenerator.generate))
        self.assertEqual(inspect.signature(Checker.check), inspect.signature(CorrectnessChecker.check))

    def test_seed_and_unique_ids(self):
        a, b = [CaseGenerator(Task('sort', sorting), 42) for _ in range(2)]
        aa, bb = [[g.generate(n) for n in (10, 4, 10, 10, 10, 10, 10, 10)] for g in (a, b)]
        self.assertEqual(aa, bb)
        self.assertEqual(len({c.id for c in aa}), len(aa))

    def test_patterns(self):
        gen = CaseGenerator(Task('sort', sorting), 7)
        cases = {c.category: c.args[0] for c in [gen.generate(20) for _ in range(7)]}
        self.assertEqual(cases['sorted'], sorted(cases['sorted']))
        self.assertEqual(cases['reversed'], sorted(cases['reversed'], reverse=True))
        self.assertLess(len(set(cases['duplicates'])), 20)
        self.assertEqual(len(set(cases['constant'])), 1)
        self.assertEqual(len(cases), 7)

    def test_schema_bounds(self):
        schema = Array(Integer(10, 12), 2, 5)
        gen = CaseGenerator(Task('schema', None, schema), 12)
        for n in (0, 1, 10, 100):
            for _ in range(14):
                case = gen.generate(n)
                data = case.args[0]
                self.assertTrue(2 <= len(data) <= 5)
                self.assertEqual(case.size, len(data))
                self.assertTrue(all(10 <= x <= 12 for x in data))

    def test_strategy_contracts(self):
        for cls in (RandomStrategy, BoundaryStrategy, SchemaStrategy):
            schema = Array(Integer(-2, 2), 0, 9)
            self.assertEqual(cls().generate(schema, 8, 42), cls().generate(schema, 8, 42))

    def test_nested_lists_no_aliasing(self):
        schema = Array(Array(Integer(1, 1), 1, 3), 3, 5)
        gen = CaseGenerator(Task('nested', None, schema))
        for _ in range(5):
            case = gen.generate(4)
        data = case.args[0]
        data[0].append(99)
        self.assertNotIn(99, data[1])

    def test_keyword_only_defaults(self):
        def f(data: list[int], factor: int = 2, *, text: str):
            return data, factor, text
        case = CaseGenerator(Task('multi', f)).generate(4)
        self.assertEqual(len(case.args), 1)
        self.assertEqual(len(case.kwargs['text']), 4)
        f(*case.args, **case.kwargs)

    def test_unannotated(self):
        def f(data): return data
        self.assertEqual(len(CaseGenerator(Task('f', f)).generate(9).args[0]), 9)

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            CaseGenerator(Task('bad', None)).generate(1)
        with self.assertRaises(ValueError):
            CaseGenerator(Task('bad', None, Integer(4, 1))).generate(1)
        with self.assertRaises(ValueError):
            CaseGenerator(Task('sort', sorting)).generate(-1)
        def unknown(data: set[int]): return data
        with self.assertRaises(TypeError):
            CaseGenerator(Task('bad', unknown)).generate(1)


class CheckerTests(unittest.TestCase):
    def setUp(self):
        self.case = TestCase('dup', ([2, 1, 2],), {}, 'duplicates', 3, 42)
        self.task = Task('sort', sorting)
        self.checker = CorrectnessChecker(self.task)
        self.ref = result(self.case, [1, 2, 2])

    def test_success_and_wrong_answer(self):
        for output, status in [([1, 2, 2], Status.SUCCESS), ([1, 2], Status.WRONG_ANSWER)]:
            actual = result(self.case, output)
            check = self.checker.check(self.case, actual, self.ref)
            self.assertEqual(check.status, status)
            self.assertIs(check.execution, actual)
            self.assertEqual(check.expected, [1, 2, 2])

    def test_all_failure_statuses(self):
        for status in Status:
            if status != Status.SUCCESS:
                self.assertEqual(self.checker.check(self.case, result(self.case, status=status), self.ref).status, status)

    def test_mutation(self):
        actual = result(self.case, [1, 2, 2], mutated=True)
        self.assertEqual(self.checker.check(self.case, actual, self.ref).status, Status.INPUT_MUTATION)
        self.task.allow_mutation = True
        self.assertEqual(self.checker.check(self.case, actual, self.ref).status, Status.SUCCESS)

    def test_reference_failure_and_missing(self):
        with self.assertRaises(ValueError):
            self.checker.check(self.case, result(self.case), result(self.case, status=Status.RUNTIME_ERROR))
        with self.assertRaises(ValueError):
            self.checker.check(self.case, result(self.case), None)
        with self.assertRaises(ValueError):
            self.checker.check(self.case, ExecutionResult('different', 's', Status.SUCCESS), self.ref)

    def test_properties_without_reference(self):
        def ordered(data, output): return output == sorted(output)
        def preserves(data, output): return Counter(data) == Counter(output)
        pc = PropertyChecker()
        checker = CorrectnessChecker(Task('props', None, properties=[pc.adapt(ordered), pc.adapt(preserves)]))
        self.assertEqual(checker.check(self.case, result(self.case, [1, 2, 2]), None).status, Status.SUCCESS)
        bad = checker.check(self.case, result(self.case, [1, 2]), None)
        self.assertEqual(bad.status, Status.WRONG_ANSWER)
        self.assertIn('preserves', bad.reason)

    def test_property_isolation(self):
        def mutate(data, output):
            data.clear(); output.clear(); return True
        output = [1, 2, 2]
        self.assertEqual(PropertyChecker().evaluate([PropertyChecker().adapt(mutate)], self.case, output), [])
        self.assertEqual(self.case.args[0], [2, 1, 2])
        self.assertEqual(output, [1, 2, 2])

    def test_property_exception(self):
        def bad(case, output): raise TypeError('bad property')
        self.assertIn('TypeError', PropertyChecker().evaluate([bad], self.case, [1])[0])

    def test_float_tolerance(self):
        self.assertEqual(self.checker.check(self.case, result(self.case, [1.0000000001]), result(self.case, [1.0])).status, Status.SUCCESS)


class ShrinkerTests(unittest.TestCase):
    def test_duplicates(self):
        original = TestCase('large', (list(range(500))*2,), {}, 'duplicates', 1000, 42)
        shrinker = Shrinker()
        small = shrinker.shrink(original, lambda c: sorted(c.args[0]) != sorted(set(c.args[0])))
        self.assertEqual(small.args[0], [0, 0])
        self.assertEqual(small.size, 2)
        self.assertEqual((small.id, small.seed, small.category), (original.id, original.seed, original.category))
        self.assertEqual(len(original.args[0]), 1000)
        self.assertLessEqual(shrinker.attempts, 200)

    def test_kwargs_and_schema_filter(self):
        case = TestCase('kw', (), {'x': [8, 8, 9, 10]}, 'random', 4, 1)
        def fails(c):
            xs = c.kwargs['x']
            return len(xs) >= 2 and all(x >= 5 for x in xs) and len(set(xs)) != len(xs)
        shrunk = Shrinker().shrink(case, fails)
        self.assertTrue(fails(shrunk))
        self.assertEqual(len(shrunk.kwargs['x']), 2)

    def test_budget(self):
        case = TestCase('budget', ([4, 3],), {}, 'random', 2, 1)
        shrinker = Shrinker(0)
        self.assertEqual(shrinker.shrink(case, lambda c: True), case)
        self.assertTrue(shrinker.budget_exhausted)
        self.assertEqual(shrinker.attempts, 0)

    def test_passing_input_unchanged(self):
        case = TestCase('ok', ([4, 3],), {}, 'random', 2, 1)
        self.assertEqual(Shrinker().shrink(case, lambda c: False), case)

    def test_end_to_end_same_status(self):
        case = TestCase('original', ([2, 1, 2, 4],), {}, 'duplicates', 4, 1)
        checker = CorrectnessChecker(Task('sort', sorting))
        def check(c):
            return checker.check(c, result(c, sorted(set(c.args[0]))), result(c, sorting(c.args[0])))
        expected_status = check(case).status
        small = Shrinker().shrink(case, lambda c: check(c).status == expected_status)
        self.assertEqual(check(small).status, Status.WRONG_ANSWER)
        self.assertEqual(small.args[0], [0, 0])
