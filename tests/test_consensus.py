"""CLI checks for published and synthetic agreement summaries."""

import contextlib
import csv
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

from designchord.__main__ import main
from designchord.checks.consensus import report
from designchord.io import digest

HEADER = "kind\tleft\tright\tmean_kappa\tsd\n"
WITHIN = "within\tA\t\t-0.4\t\nwithin\tB\t\t0.7\t0.03\n"
PAIR = "between\tA\tB\t0.1\t0.0\n"
VALID = HEADER + WITHIN + PAIR


class ConsensusTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = Path(tmp.name) / "input.tsv"
        self.out = Path(tmp.name) / "report"

    def cli(self, *args):
        self.errors = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(self.errors):
            return main(["consensus", *args, "-o", str(self.out)])

    def summary(self):
        return json.loads((self.out / "summary.json").read_text(encoding="utf8"))

    def check_tables(self, data, comparisons, contrasts):
        self.assertCountEqual(
            [
                (r["kind"], r["left"], r["right"], r["mean_kappa"], r["sd"])
                for r in data["comparisons"]
            ],
            comparisons,
        )
        self.assertCountEqual(
            [(r["left"], r["right"], r["left_gap"], r["right_gap"]) for r in data["contrasts"]],
            contrasts,
        )

    def reject(self, raw):
        self.src.write_text(raw, encoding="utf8")
        with self.assertRaises(ValueError):
            report(self.src, self.out)
        self.assertFalse(self.out.exists())

    def test_published_demo(self):
        self.assertEqual(self.cli("--demo"), 0, self.errors.getvalue())
        data = self.summary()
        self.assertEqual(data["source"], "PUBLISHED")
        self.assertEqual(data["study"]["doi"], "10.1038/s41746-026-02771-7")
        gpt, llama = "GPT-4o.NavigatorAI", "Llama-3.3-70B-Instruct.batch"
        self.check_tables(
            data,
            [
                ("within", gpt, "", 0.77, 0.03),
                ("within", llama, "", 0.96, 0.03),
                ("between", gpt, llama, 0.44, 0.11),
                ("reference", gpt, "", 0.39, 0.06),
                ("reference", llama, "", 0.15, 0.02),
            ],
            [(gpt, llama, 0.33, 0.52)],
        )
        html = (self.out / "index.html").read_text(encoding="utf8")
        self.assertIn('<html lang="en">', html)
        self.assertIn("Show reference", html)
        self.assertIn("0.44", html)

    def test_synthetic_partial_panel(self):
        status = self.cli("--synthetic")
        self.assertEqual(status, 0, self.errors.getvalue())
        data = self.summary()
        self.assertEqual(data["source"], "SYNTHETIC")
        self.assertIsNone(data["study"])
        self.assertEqual(data["models"], 4)
        self.assertEqual(data["possible_pairs"], 6)
        self.assertEqual(data["missing_sd"], 1)
        self.check_tables(
            data,
            [
                ("within", "A", "", 0.90, 0.02),
                ("within", "B", "", 0.88, 0.02),
                ("within", "C", "", 0.82, 0.05),
                ("within", "D", "", 0.0, None),
                ("between", "A", "B", -0.70, 0.04),
                ("between", "A", "C", 0.76, 0.03),
                ("between", "B", "C", -0.62, 0.08),
                ("between", "A", "D", 0.0, 0.0),
                ("between", "C", "D", 0.0, 0.05),
            ],
            [
                ("A", "B", 1.60, 1.58),
                ("A", "C", 0.14, 0.06),
                ("B", "C", 1.50, 1.44),
                ("A", "D", 0.90, 0.0),
                ("C", "D", 0.82, 0.0),
            ],
        )
        html = (self.out / "index.html").read_text(encoding="utf8")
        self.assertIn('<html lang="en">', html)
        self.assertIn("Synthetic example", html)
        self.assertIn("Agreement matrix", html)
        self.assertNotIn('id="ref"', html)
        self.assertNotIn("doi.org", html)
        matrix = html.split('<table class="matrix">')[1].split("</table>")[0]
        cells = re.findall(r"<td[^>]*>([^<]+)</td>", matrix)
        self.assertEqual(
            [cells[i : i + 4] for i in range(0, len(cells), 4)],
            [
                ["0.90", "-0.70", "0.76", "0.00"],
                ["-0.70", "0.88", "-0.62", "—"],
                ["0.76", "-0.62", "0.82", "0.00"],
                ["0.00", "—", "0.00", "0.00"],
            ],
        )

    def test_unsorted_archive_and_extreme_values(self):
        raw = HEADER + (
            "between\tB\tA\t-1\t0\n"
            "reference\tA\t\t0.2\t0.02\n"
            "within\tA\t\t1\t0\n"
            "within\tB\t\t-1\t0\n"
            "within\tC\t\t0.8\t0.25\n"
        )
        self.src.write_text(raw, encoding="utf-8-sig")
        data = report(self.src, self.out)
        self.assertEqual(data["source"], "ARCHIVE")
        self.assertIsNone(data["study"])
        self.assertEqual(data["possible_pairs"], 3)
        self.assertEqual(
            data["contrasts"], [dict(left="B", right="A", left_gap=0.0, right_gap=2.0)]
        )
        html = (self.out / "index.html").read_text(encoding="utf8")
        self.assertIn('id="ref"', html)
        self.assertIn('left:100.000000%">2</span>', html)
        self.assertIn("SD", html)

    def test_signed_gaps_and_missing_sd(self):
        self.src.write_text(VALID, encoding="utf8")
        status = self.cli("--input", str(self.src))
        self.assertEqual(status, 0, self.errors.getvalue())
        data = self.summary()
        self.assertEqual(data["input_sha256"], digest(self.src))
        sd = {(r["kind"], r["left"]): r["sd"] for r in data["comparisons"]}
        self.assertEqual(sd, {("within", "A"): None, ("within", "B"): 0.03, ("between", "A"): 0})
        with (self.out / "contrasts.tsv").open(encoding="utf8", newline="") as stream:
            table = list(csv.DictReader(stream, delimiter="\t"))
        for rows in (data["contrasts"], table):
            (pair,) = rows
            self.assertEqual((pair["left"], pair["right"]), ("A", "B"))
            self.assertAlmostEqual(float(pair["left_gap"]), -0.5)
            self.assertAlmostEqual(float(pair["right_gap"]), 0.6)
        html = (self.out / "index.html").read_text(encoding="utf8")
        self.assertIn('<html lang="en">', html)
        self.assertIn("Archived study summaries", html)
        self.assertIn("SD missing", html)

    def test_invalid_numbers(self):
        for value in ("", "nan", "inf", "-1.01", "1.01", "bad"):
            with self.subTest(mean=value):
                self.reject(VALID.replace("0.1", value))
        for value in ("-0.01", "2.01", "nan", "inf", "bad"):
            with self.subTest(sd=value):
                self.reject(VALID.replace("0.03", value))

    def test_missing_or_duplicate_comparisons(self):
        for raw in (
            HEADER + WITHIN,
            HEADER + PAIR,
            VALID + "between\tA\tC\t0.2\t\n",
            VALID + "reference\tC\t\t0.2\t\n",
            VALID + "between\tB\tA\t0.2\t\n",
            VALID + "between\tA\tA\t0.2\t\n",
            VALID + "within\tA\t\t0.2\t\n",
        ):
            with self.subTest(raw=raw):
                self.reject(raw)

    def test_strict_tsv_schema(self):
        for raw in (
            VALID.replace("mean_kappa", "mean"),
            VALID.replace("within\tA\t\t", "within\tA\tB\t"),
            VALID + "reference\tA\tB\t0.4\t\n",
            VALID + "other\tA\t\t0.4\t\n",
            VALID.replace("within\tA", "within\t<script>"),
            VALID.rstrip("\n") + "\textra\n",
        ):
            with self.subTest(raw=raw):
                self.reject(raw)

    def test_exactly_one_input_required(self):
        for args in (
            [],
            ["--demo", "--input", str(self.src)],
            ["--synthetic", "--demo"],
            ["--synthetic", "--input", str(self.src)],
        ):
            with self.subTest(args=args), self.assertRaises(SystemExit) as error:
                self.cli(*args)
            self.assertEqual(error.exception.code, 2)
            self.assertFalse(self.out.exists())

    def test_existing_output_is_untouched(self):
        self.out.mkdir()
        with self.assertRaises(FileExistsError):
            report(None, self.out)
        self.assertEqual(list(self.out.iterdir()), [])
