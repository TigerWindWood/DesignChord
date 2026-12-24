"""Tests for trial registration, matching, censoring and descriptive comparisons."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from designchord.__main__ import main
from designchord.checks.assessment import ENDPOINTS, assess


class AssessmentTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        folder = Path(d.name)
        self.out = folder / "run"
        self.x = folder / "x.tsv"
        self.y = folder / "y.tsv"
        self.p = "id\tendpoint\tcontext\ta\tb\n"
        self.o = "id\tendpoint\tcontext\tvalue\n"

    def run_tables(self, forecasts, measurements):
        self.x.write_text(self.p + forecasts)
        self.y.write_text(self.o + measurements)
        lock = assess(self.out, self.x)
        self.assertEqual(lock["status"], "LOCKED")
        self.assertFalse((self.out / "results").exists())
        report = assess(self.out, self.x, self.y, anchor=lock["fingerprint"])
        self.assertTrue(report["independent_anchor_checked"])
        return report["endpoints"]

    def test_demo(self):
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            self.assertEqual(main(["assess", "--demo", "-o", str(self.out)]), 0)
        self.assertIn("SYNTHETIC", log.getvalue())
        data = json.loads((self.out / "results/assessment.json").read_text())
        self.assertEqual(set(data["endpoints"]), set(ENDPOINTS))
        self.assertEqual(data["status"], "SYNTHETIC")
        results = (self.out / "results/metrics.tsv").read_text().splitlines()[1:]
        self.assertEqual(len(results), 5)
        self.assertTrue(all(line.startswith("SYNTHETIC\t") for line in results))
        with self.assertRaises(FileExistsError):
            assess(self.out, demo=True)

    def test_subset_and_order(self):
        data = self.run_tables(
            "i1\tsolubility\tc1\t0.2\t0.5\ni2\tsolubility\tc2\t\t1\ni3\tsolubility\tc1\t1\t1\n",
            "i2\tsolubility\tc2\t0\ni1\tsolubility\tc1\t0\n",
        )["solubility"]
        self.assertEqual(data["observations"], 2)
        self.assertEqual(data["methods"]["a"]["forecasts"], 2)
        self.assertAlmostEqual(data["methods"]["b"]["available"]["loss"], 0.625)
        self.assertEqual(data["methods"]["a"]["paired"]["n"], 1)
        self.assertAlmostEqual(data["paired_loss_a_minus_b"], -0.21)
        with self.assertRaises(FileExistsError):
            assess(self.out, self.x, self.y)

    def test_all_missing_is_unavailable(self):
        outcomes = self.run_tables("i1\tsolubility\tc1\t\t\n", "")
        for data in outcomes.values():
            self.assertEqual(data["comparison"], "NOT_ESTIMABLE")
            self.assertIsNone(data["paired_loss_a_minus_b"])
            self.assertIsNone(data["methods"]["a"]["available"]["loss"])
        self.assertIn("NA", (self.out / "results/metrics.tsv").read_text())

    def test_no_overlap(self):
        data = self.run_tables(
            "i1\tsolubility\tc1\t0\t\ni2\tsolubility\tc1\t\t1\n",
            "i1\tsolubility\tc1\t0\ni2\tsolubility\tc1\t1\n",
        )["solubility"]
        self.assertEqual(data["methods"]["a"]["available"]["loss"], 0)
        self.assertIsNone(data["paired_loss_a_minus_b"])

    def test_censoring(self):
        data = self.run_tables(
            "i1\taggregation\tc\t82\t99\ni2\taggregation\tc\t60\t63\n",
            "i1\taggregation\tc\t>90\ni2\taggregation\tc\t62\n",
        )["aggregation"]
        self.assertEqual(data["censored"], 1)
        self.assertEqual(data["methods"]["a"]["paired"]["lower_bound"], 5)
        self.assertEqual(data["methods"]["b"]["paired"]["lower_bound"], 0.5)
        self.assertEqual(data["paired_loss_a_minus_b"], 1)

    def test_censored_only_is_not_perfect(self):
        data = self.run_tables("i1\taggregation\tc\t99\t98\n", "i1\taggregation\tc\t>90\n")[
            "aggregation"
        ]
        self.assertIsNone(data["paired_loss_a_minus_b"])
        self.assertEqual(data["methods"]["a"]["available"]["lower_bound"], 0)

    def test_mismatched_context(self):
        with self.assertRaisesRegex(ValueError, "unregistered"):
            self.run_tables("i1\tsolubility\tc1\t1\t1\n", "i1\tsolubility\tc2\t1\n")

    def test_invalid(self):
        row = "i1\tsolubility\tc1\t1\t1\n"
        for malformed in (
            "",
            row + row,
            row + "i2\n",
            row.replace("1\t1\n", "1\tnan\n"),
            row.replace("1\t1\n", "1\t1.1\n"),
            row.replace("solubility", "other"),
        ):
            with self.subTest(row=malformed), self.assertRaises(ValueError):
                self.x.write_text(self.p + malformed)
                assess(self.out, self.x)
        with self.assertRaises(ValueError):
            self.run_tables(row, "i1\tsolubility\tc1\t0.4\n")

    def test_integrity(self):
        self.x.write_text(self.p + "i1\tsolubility\tc1\t0\t1\n")
        assess(self.out, self.x)
        with self.assertRaisesRegex(ValueError, "fingerprint"):
            assess(self.out, self.x, self.y, anchor="changed")
        self.x.write_text(self.p + "i1\tsolubility\tc1\t1\t0\n")
        with self.assertRaisesRegex(ValueError, "changed"):
            assess(self.out, self.x, self.y)
