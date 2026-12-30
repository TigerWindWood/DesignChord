"""Regression checks for descriptive archive summaries."""

import contextlib
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

from designchord.__main__ import main
from designchord.checks.composition import analyze, report


class CompositionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "results"
        self.input = self.root / "data.tsv"

    def test_all_labelled_records_and_length_histogram(self):
        self.input.write_text("method\tsequence\nA\tAA\na\tAA\nb\tCXXXA\n\tGG\n")
        with contextlib.redirect_stdout(io.StringIO()):
            status = main(
                ["composition", "--input", str(self.input), "--synthetic", "-o", str(self.out)]
            )
        self.assertEqual(status, 0)
        data = json.loads((self.out / "summary.json").read_text())
        self.assertEqual(data["excluded_unlabelled"], 1)
        self.assertEqual(data["methods"]["a"]["proposals"], 2)
        self.assertTrue(data["methods"]["a"]["equal_lengths"])
        pooled = data["pooled"]
        self.assertEqual(pooled["lengths"], {"2": 2, "5": 1})
        self.assertFalse(pooled["equal_lengths"])
        self.assertEqual(pooled["unknown"], 3)
        self.assertAlmostEqual(pooled["fractions"]["A"], 5 / 6)
        self.assertAlmostEqual(sum(pooled["fractions"].values()), 1)
        with (self.out / "composition.tsv").open() as f:
            cells = list(csv.DictReader(f, delimiter="\t"))
        self.assertEqual(len(cells), 60)
        self.assertTrue(all(c["source"] == "SYNTHETIC" for c in cells))
        html = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertIn('<html lang="en">', html)
        self.assertIn("Lengths vary across proposals.", html)
        self.assertIn("Frequency by source", html)
        self.assertNotIn("CXXXA", str(data))

    def test_preselection_archive_preserves_duplicates_and_multichain_totals(self):
        (self.root / "plan.json").write_text('{"demo": true}')
        (self.root / "support.tsv").write_text(
            "job\tselected\tsequences\n1\t0\tA=AAA\n2\t1\tA=CC|B=GG\n"
        )
        (self.root / "origins.tsv").write_text(
            "job\tmethod\n1\tfirst\n1\tfirst\n1\tsecond\n2\tsecond\n2\t\n"
        )
        data = analyze(self.root)
        self.assertEqual(data["source"], "SYNTHETIC")
        self.assertEqual(data["pooled"]["proposals"], 4)
        self.assertEqual(data["pooled"]["lengths"], {"3": 3, "4": 1})
        self.assertEqual(data["methods"]["first"]["counts"]["A"], 6)
        self.assertEqual(data["methods"]["second"]["standard"], 7)

    def test_undefined_is_distinct_from_zero(self):
        src = self.root / "archive.csv"
        src.write_text("method,sequence\na,XXX\n", encoding="utf-8-sig")
        stats = report(src, self.out)
        self.assertIsNone(stats["pooled"]["fractions"]["A"])
        self.assertEqual(stats["pooled"]["min_length"], 3)
        self.assertNotIn("0.00%", (self.out / "index.html").read_text())
        with self.assertRaises(FileExistsError):
            report(src, self.out)

    def test_invalid_archive(self):
        for row in ("a\tA-", "\tAAA", "a\t", "a\tGG\textra"):
            self.input.write_text("method\tsequence\n" + row + "\n")
            with self.subTest(row=row), self.assertRaises(ValueError):
                report(self.input, self.out)
            self.assertFalse(self.out.exists())
        (self.root / "origins.tsv").write_text("job\tmethod\n2\ta\n")
        (self.root / "support.tsv").write_text("job\tsequences\n1\tA=AAA\n")
        with self.assertRaisesRegex(ValueError, "missing"):
            analyze(self.root)

    def test_reference_reports_observed_chain_lengths_and_counts(self):
        src = self.root / "a&b.pdb"
        src.write_text(
            "SEQRES   1 A    2  GLY GLY\n"
            "ATOM      1  CA  GLY A   1       0.000   0.000   0.000  1.00 50.00           C\n"
            "ATOM      2  CA  ALA B   1       3.800   0.000   0.000  1.00 50.00           C\n"
            "END\n"
        )
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            status = main(["composition", "--input", str(src), "-o", str(self.out)])
        self.assertEqual(status, 0)
        self.assertIn("REFERENCE", stream.getvalue())
        self.assertNotIn("proposals", stream.getvalue())
        data = json.loads((self.out / "summary.json").read_text())
        self.assertEqual(data["source"], "REFERENCE")
        self.assertNotIn("methods", data)
        self.assertNotIn("proposals", data["pooled"])
        self.assertEqual(data["chain_lengths"], {"A": 1, "B": 1})
        self.assertEqual(data["pooled"]["standard"], 2)
        self.assertEqual(data["pooled"]["fractions"]["A"], 0.5)
        self.assertEqual(data["pooled"]["fractions"]["T"], 0)
        html = (self.out / "index.html").read_text()
        self.assertIn("a&amp;b.pdb", html)
        self.assertIn('<html lang="en">', html)
        self.assertIn("Reference structure composition", html)
        self.assertIn("<b>G</b>Glycine", html)
        self.assertIn("<b>A</b>Alanine", html)
        self.assertIn(data["input_sha256"][src.name], html)
        with (self.out / "composition.tsv").open() as f:
            cells = list(csv.DictReader(f, delimiter="\t"))
        self.assertEqual(len(cells), 20)
        self.assertTrue(all(c["scope"] == "reference" and not c["method"] for c in cells))
        with (self.out / "lengths.tsv").open() as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        self.assertEqual([(r["chain"], r["length"]) for r in rows], [("A", "1"), ("B", "1")])
        with self.assertRaises(FileExistsError):
            report(src, self.out)

    def test_reference_only_unknown_has_no_denominator(self):
        src = self.root / "ref.pdb"
        src.write_text(
            "ATOM      1  CA  UNK A   1       0.000   0.000   0.000  1.00 50.00           C\nEND\n"
        )
        data = report(src, self.out)
        self.assertEqual(data["pooled"]["unknown"], 1)
        self.assertEqual(data["pooled"]["standard"], 0)
        self.assertTrue(all(v is None for v in data["pooled"]["fractions"].values()))
        html = (self.out / "index.html").read_text()
        self.assertIn("Reference only", html)
        self.assertNotIn("0.00%", html)

    def test_missing_ca_and_synthetic_reference_are_rejected(self):
        src = self.root / "ref.pdb"
        src.write_text(
            "ATOM      1  N   GLY A   1       0.000   0.000   0.000  1.00 50.00           N\nEND\n"
        )
        with self.assertRaisesRegex(ValueError, "no CA"):
            report(src, self.out)
        with self.assertRaisesRegex(ValueError, "--synthetic"):
            report(src, self.out, synthetic=True)
        self.assertFalse(self.out.exists())
