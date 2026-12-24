"""Independent tests of the published control calculations."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.assess_controls import expression_metrics, reference


class ControlTests(unittest.TestCase):
    def test_offline_examples_without_site_packages(self):
        with tempfile.TemporaryDirectory() as temp:
            for module, options, expected in (
                ("scripts.assess_controls", [], "expression.tsv"),
                ("designchord", ["assess", "--demo"], "results/metrics.tsv"),
            ):
                dest = Path(temp) / module
                subprocess.run(
                    [sys.executable, "-S", "-m", module, *options, "-o", str(dest)],
                    cwd=Path(__file__).resolve().parents[1],
                    check=True,
                    capture_output=True,
                )
                self.assertTrue((dest / expected).is_file())

    def test_summary_expression(self):
        results = expression_metrics()
        self.assertEqual(len(results), 12)
        self.assertEqual({r["n"] for r in results}, {3100})
        self.assertAlmostEqual(results[0]["accuracy"], (939 + 873) / 3100)
        self.assertAlmostEqual(results[0]["sensitivity"], 939 / 1550)
        self.assertAlmostEqual(results[0]["specificity"], 873 / 1550)
        self.assertEqual(round(results[0]["mcc"], 2), 0.17)
        self.assertLess(results[9]["mcc"], 0)

    def test_exclusion_by_study(self):
        a, b, c = [(i, "e", i // 2) for i in range(3)]
        y = {a: (1, False), b: (0, False), c: (1, False)}
        self.assertEqual(reference(y, True), {a: 1, b: 1, c: 0.5})
        y[b] = (1, False)
        self.assertEqual(reference(y, True), {a: 1, b: 1, c: 1})
        with self.assertRaisesRegex(ValueError, "two groups"):
            reference({a: (1, False)}, True)

    def test_uncertain_median(self):
        a, b, c = [(i, "e", i // 2) for i in range(3)]
        y = {a: (1, False), b: (3, True), c: (1, False)}
        with self.assertRaisesRegex(ValueError, "median"):
            reference(y, False)
        y[3, "e", 0] = (2, False)
        self.assertEqual(reference(y, False)[c], 2)
