"""Agreement counts, denominator semantics and the offline report."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from designchord.__main__ import main
from designchord.checks.site_consensus import parse, report, summarize
from designchord.io import digest

EX = Path(__file__).resolve().parents[1] / "examples/verification/site_consensus"
HEADER = "reporting\tsites\tunanimous\tdiscordant\n"


class SiteConsensusTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "results"

    def test_cli_mixed_coverage(self):
        src = EX / "mixed.tsv"
        argv = [
            "site-consensus",
            "--input",
            str(src),
            "--synthetic",
            "--methods",
            "4",
            "-o",
            str(self.out),
        ]
        with contextlib.redirect_stdout(io.StringIO()) as log:
            self.assertEqual(main(argv), 0)
        self.assertIn("100 sites | 28 unknown", log.getvalue())
        stats = json.loads((self.out / "summary.json").read_text(encoding="utf8"))
        self.assertEqual(stats["input_sha256"], digest(src))
        self.assertEqual(stats["fully_reported"], 66)
        self.assertEqual(stats["fully_resolved"], 60)
        self.assertAlmostEqual(stats["complete_case_rate"], 40 / 60)
        self.assertEqual((stats["lower_bound"], stats["upper_bound"]), (0.40, 0.68))
        self.assertEqual(
            stats["counts"],
            dict(confirmed=40, discordant=32, partial=14, unresolved=10, insufficient=4),
        )
        html = (self.out / "index.html").read_text(encoding="utf8")
        for label in ("SYNTHETIC", "40.0% – 68.0%", "66.7%", digest(src)):
            self.assertIn(label, html)
        self.assertNotIn("https:", html)
        self.assertNotIn("<script", html)
        self.assertIn("3\t23\t0\t9\t11\t3\t0\n", (self.out / "coverage.tsv").read_text())
        with self.assertRaises(FileExistsError):
            report(src, self.out, 4)

    def test_synthetic_proposals_unresolved(self):
        stats = report(EX / "proposals.tsv", self.out, 2, synthetic=True)
        self.assertEqual(stats["counts"]["unresolved"], 6)
        self.assertIsNone(stats["complete_case_rate"])
        self.assertEqual((stats["lower_bound"], stats["upper_bound"]), (0, 1))
        self.assertIn("Not estimable", (self.out / "index.html").read_text(encoding="utf8"))

    def test_synthetic_demo_has_confirmed_disagreement(self):
        stats = report(EX / "demo.tsv", self.out, 3, synthetic=True)
        self.assertEqual(stats["unknown"], 0)
        self.assertEqual(stats["counts"]["discordant"], 6)
        self.assertEqual(stats["complete_case_rate"], 0)
        self.assertEqual(stats["upper_bound"], 0)

    def test_missing_methods_cannot_erase_disagreement(self):
        raw = ("\ufeff" + HEADER + "0\t1\t0\t0\n2\t9\t5\t3\n").encode()
        rows = parse(raw, 3)
        self.assertEqual([r["reporting"] for r in rows], [2, 0])
        stats = summarize(rows, 3)
        self.assertIsNone(stats["complete_case_rate"])
        self.assertEqual(stats["lower_bound"], 0)
        self.assertEqual(stats["upper_bound"], 0.7)
        self.assertEqual(sum(stats["counts"].values()), stats["sites"])

    def test_complete_agreement_and_empty_stratum(self):
        raw = (HEADER + "0\t0\t0\t0\n2\t9\t9\t0\n").encode()
        stats = summarize(parse(raw, 2), 2)
        self.assertEqual(stats["complete_case_rate"], 1)
        self.assertEqual(stats["lower_bound"], stats["upper_bound"])

    def test_bad_archive_rejected_before_writing(self):
        source = self.out.with_name("bad.tsv")
        for body in (
            "",
            "0\t0\t0\t0",
            "2\t9\t5\t5",
            "3\t4\t2\t2",
            "1\t1\t1\t0",
            "0\t1\t0\t1",
            "1\t1\t0\t0\n1\t2\t0\t0",
            "2\t3.5\t3\t0",
            "2\t5\t4\t-1",
            "2\t3\t1",
            "2\t3\t1\t2\textra",
        ):
            with self.subTest(body=body), self.assertRaises(ValueError):
                source.write_text(HEADER + body)
                report(source, self.out, 2)
            self.assertFalse(self.out.exists())
        with self.assertRaises(ValueError):
            parse(b"method\tid\tsequence\n", 2)
        with self.assertRaises(ValueError):
            report(EX / "mixed.tsv", self.out, 1)
