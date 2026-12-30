"""Checks for aggregate reports on fixed example records. No model dependencies."""

import csv
import json
import re
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from designchord.checks.composition import generated_report
from designchord.demo import demo
from designchord.results import collect
from designchord.structure import chains


class GeneratedReportTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.dest = self.root / "report" / "composition"

    def summarize(self, n):
        return generated_report(self.root, self.dest, synthetic=True, demo=False, expected=n)

    def test_demo_collects_composition_without_second_command(self):
        summary = demo(self.root)
        self.assertEqual(summary["samples_valid"], 12)
        self.assertEqual(summary["composition"]["proposals"], 5)
        self.assertEqual(summary["composition"]["standard"], 30)
        self.assertEqual(summary["composition"]["source"], "SYNTHETIC")
        directory = self.root / "run" / "report"
        view = (directory / "index.html").read_text()
        self.assertIn("Comparison of protein sequence generation models", view)
        self.assertIn("Synthetic demonstration data", view)
        self.assertIn("Source labels", view)
        self.assertIn('<html lang="en">', view)
        for name in ("index.html", "composition.tsv", "lengths.tsv"):
            self.assertIn(f'href="composition/{name}"', view)
            self.assertTrue((directory / "composition" / name).is_file())
        heatmap = (directory / "composition" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<html lang="en">', heatmap)
        self.assertIn("Generated sequence composition", heatmap)
        actual = json.loads((directory / "composition" / "summary.json").read_text())
        with (self.root / "proposals.tsv").open() as f:
            records = list(csv.DictReader(f, delimiter="\t"))
        expected = Counter("".join(row["sequence"] for row in records))
        self.assertEqual(Counter(actual["pooled"]["counts"]), expected)
        self.assertEqual(
            {k: v["proposals"] for k, v in actual["methods"].items()},
            Counter(row["method"] for row in records),
        )

    def test_reference_and_imported_records_cannot_change_totals(self):
        # Same job with two generated origins plus an imported copy. Preserve multiplicity.
        (self.root / "support.tsv").write_text(
            "job\tsequences\tselected\n1\tA=AX\t0\n2\tB=CC\t1\n3\tA=YYY\t1\n"
        )
        (self.root / "origins.tsv").write_text(
            "job\tmethod\tkind\treference\n"
            "1\ta\tgenerated\tref.pdb\n1\ta\tgenerated\tref.pdb\n"
            "1\ta\timported\tref.pdb\n2\tb\tgenerated\tref.pdb\n"
            "3\tcontrol\timported\tref.pdb\n3\t\tgenerated\tref.pdb\n"
        )
        reference = self.root / "ref.pdb"
        copies = []
        for code, expected in (("GLY", "G"), ("ALA", "A")):
            reference.write_text(
                f"ATOM      1  CA  {code} A   1       0.000   0.000   0.000  1.00 50.00           C\nEND\n"
            )
            self.assertEqual(chains(reference)["A"][0], expected)
            status = self.summarize(6)
            self.assertEqual(status["excluded_other"], 2)
            self.assertEqual(status["excluded_unlabelled"], 1)
            self.assertEqual(status["proposals"], 3)
            self.assertEqual(status["unknown"], 2)
            copies.append({f.name: f.read_bytes() for f in self.dest.iterdir()})
        self.assertEqual(copies[0], copies[1])
        data = json.loads(copies[0]["summary.json"])
        self.assertEqual(data["pooled"]["standard"], 4)
        self.assertEqual(data["pooled"]["fractions"]["A"], 0.5)
        self.assertEqual(data["pooled"]["fractions"]["C"], 0.5)
        self.assertEqual(data["pooled"]["fractions"]["Y"], 0)
        self.assertEqual(set(data["methods"]), {"a", "b"})

    def test_only_one_heatmap_is_written_and_linked_on_each_collection(self):
        demo(self.root)
        run = self.root / "run"
        report = run / "report"
        for step in ("initial", "repeat"):
            with self.subTest(step=step):
                if step == "repeat":
                    collect(run)
                pages = [p.name for p in (report / "composition").glob("*.html")]
                self.assertEqual(pages, ["index.html"])
                view = (report / "index.html").read_text(encoding="utf-8")
                links = re.findall(r'href="composition/([^"]+\.html)"', view)
                self.assertEqual(links, pages)

    def test_old_and_import_only_runs_do_not_imply_generation(self):
        self.assertEqual(self.summarize(0)["status"], "unavailable")
        (self.root / "support.tsv").write_text("job\tsequences\n1\tA=AA\n")
        for origins in ("job\tmethod\n1\ta\n", "job\tmethod\tkind\n1\ta\timported\n"):
            (self.root / "origins.tsv").write_text(origins)
            self.assertEqual(self.summarize(1)["status"], "unavailable")
            self.assertFalse(self.dest.exists())

    def test_mismatched_counts_and_existing_files_are_protected(self):
        (self.root / "support.tsv").write_text("job\tsequences\n1\tA=AA\n")
        (self.root / "origins.tsv").write_text("job\tmethod\tkind\n1\ta\tgenerated\n")
        with self.assertRaisesRegex(ValueError, "count differs"):
            self.summarize(2)
        self.dest.mkdir(parents=True)
        (self.dest / "index.html").write_text("unrelated")
        with self.assertRaisesRegex(ValueError, "already occupies"):
            self.summarize(1)
        self.assertEqual((self.dest / "index.html").read_text(), "unrelated")
