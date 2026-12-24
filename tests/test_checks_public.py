import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from designchord.checks.timing import compare
from scripts.reproduce_verification import demo

EX = Path(__file__).resolve().parents[1] / "examples/verification/checks"


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.src = (EX / "times.tsv").read_text(encoding="utf8")
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "times.tsv"

    def test_demo(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            demo()
        self.assertIn("DEMO_OK", out.getvalue())

    def test_counts(self):
        r = compare(EX / "times.tsv")
        self.assertEqual(r["matched"], 2)
        self.assertEqual(r["states"], {"fresh": 4, "reused": 2, "failed": 1})
        self.assertAlmostEqual(r["median_pair_ratio"], 1.225)

    def test_clock(self):
        self.path.write_text(self.src.replace("wall", "compute", 1))
        self.assertEqual(compare(self.path)["pairs"][0]["issues"], ["clock"])

    def test_budget(self):
        self.path.write_text(self.src.replace("1slot", "2slot", 1))
        self.assertIsNone(compare(self.path)["pairs"][0]["ratio_A_over_B"])

    def test_unknown(self):
        self.path.write_text(self.src.replace("cpu", "unknown"))
        self.assertIsNone(compare(self.path)["median_pair_ratio"])

    def test_incomplete(self):
        self.path.write_text(self.src.replace("fresh", "failed", 1))
        self.assertEqual(compare(self.path)["pairs"][0]["issues"], ["incomplete"])
