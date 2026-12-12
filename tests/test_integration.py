import inspect
import unittest
from importlib import import_module
from pkgutil import walk_packages

import codearena
from codearena.core.plugins import Checker, Generator, Reporter
from codearena.demo import MockDashboard, mock_experiment
from codearena.reporting.dashboard import Dashboard, JsonReporter
from codearena.testing.checker import CorrectnessChecker
from codearena.testing.generator import TestGenerator as CaseGenerator


class Contracts(unittest.TestCase):
    def test_imports(self):
        for module in walk_packages(codearena.__path__, "codearena."):
            with self.subTest(module=module.name):
                import_module(module.name)

    def test_plugins(self):
        for interface, implementation, method in [
            (Generator, CaseGenerator, "generate"),
            (Checker, CorrectnessChecker, "check"),
            (Reporter, Dashboard, "render"),
            (Reporter, JsonReporter, "render"),
            (Reporter, MockDashboard, "render"),
        ]:
            with self.subTest(plugin=implementation):
                self.assertEqual(
                    inspect.signature(getattr(interface, method)),
                    inspect.signature(getattr(implementation, method)),
                )

    def test_demo(self):
        experiment = mock_experiment()
        experiment.task = "<example>"
        html = MockDashboard().render(experiment)
        self.assertIn("&lt;example&gt;", html)
        self.assertIn("[1, 2, 2]", html)
        for check in experiment.checks:
            self.assertIn(check.execution.solution_id, html)
            self.assertIn(check.execution.test_id, {case.id for case in experiment.cases})
