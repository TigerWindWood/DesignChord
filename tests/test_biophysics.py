"""Evidence coverage uses archived records and synthetic job identifiers."""

import csv
import hashlib
import tempfile
import unittest
from pathlib import Path

from designchord.biophysics import COLUMNS, biophysical_evidence
from designchord.io import table


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "observations.tsv"
        self.jobs = {"A", "B", "C", "D"}
        self.row = dict(
            job="A",
            property="solubility",
            evidence="measured",
            value="0",
            unit="mg/mL",
            context="condition 1",
            source="fixture",
            replicate="r1",
        )

    def read(self, *rows):
        table(self.file, COLUMNS, rows)
        return biophysical_evidence(self.file, self.jobs)

    def test_counts_use_distinct_inputs_and_preserve_observations(self):
        rows, stats = self.read(
            self.row,
            dict(self.row, replicate="r2"),
            dict(self.row, job="B", evidence="predicted", unit="score"),
            dict(self.row, job="C", context="condition 2"),
            dict(self.row, job="C", evidence="predicted", unit="score"),
            dict(self.row, job="D", property="soluble_expression", value="low", unit="category"),
        )
        self.assertEqual(rows[0]["value"], "0")
        self.assertEqual(len(rows), 6)
        self.assertEqual(stats["source_sha256"], hashlib.sha256(self.file.read_bytes()).hexdigest())
        by_name = {r["property"]: r for r in stats["coverage"]}
        self.assertEqual(
            by_name["solubility"],
            dict(
                property="solubility",
                inputs=4,
                measured_only=1,
                predicted_only=1,
                both=1,
                unreported=1,
            ),
        )
        self.assertEqual(by_name["soluble_expression"]["measured_only"], 1)
        self.assertEqual(by_name["soluble_expression"]["unreported"], 3)
        self.assertEqual(by_name["aggregation"]["unreported"], 4)

    def test_missing_evidence_and_empty_plan(self):
        for jobs in (self.jobs, set()):
            rows, stats = biophysical_evidence(None, jobs)
            self.assertEqual(rows, [])
            self.assertIsNone(stats["source_sha256"])
            self.assertTrue(all(r["unreported"] == len(jobs) for r in stats["coverage"]))

    def test_observation_identity_is_independent_of_value_or_unit(self):
        with self.assertRaisesRegex(ValueError, "Duplicate observation"):
            self.read(self.row, dict(self.row, value="9", unit="other"))

    def test_censored_values_preserve_direction_and_scale(self):
        for value in (">90", "<0.4", "≥12", "≤1"):
            with self.subTest(value=value):
                rows, stats = self.read(
                    dict(self.row, property="aggregation", value=value, unit="°C")
                )
                self.assertEqual(rows[0]["value"], value)
                self.assertEqual(stats["records"], 1)
        for value in (">", "<<4", ">NaN", "<inf", "<script>", ">90 °C"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.read(dict(self.row, value=value))

    def test_invalid_record(self):
        for changes in (
            {"job": "missing"},
            {"property": "other"},
            {"evidence": "guessed"},
            {"value": "NaN"},
            {"value": "inf"},
            {"value": "no data"},
            {"value": "=bad", "unit": "category"},
            {"source": "=bad"},
            {"context": ""},
            {"context": "x\ny"},
            {"unit": "N/A"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.read(dict(self.row, **changes))

    def test_strict_tabular_format(self):
        header = COLUMNS.replace(" ", "\t")
        for data in ("", header + "\tjob\n", header + "\nx\ty\n", header + '\n"unclosed'):
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.file.write_text(data)
                biophysical_evidence(self.file, self.jobs)

    def test_utf8_bom_and_reordered_columns(self):
        with self.file.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, list(reversed(COLUMNS.split())), delimiter="\t")
            writer.writeheader()
            writer.writerow(self.row)
        rows, _ = biophysical_evidence(self.file, self.jobs)
        self.assertEqual(rows, [self.row])


class BiophysicalReportTests(unittest.TestCase):
    def setUp(self):
        from designchord.demo import demo
        from designchord.io import read_json

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.file = self.root / "external.tsv"
        demo(self.root / "demo")
        self.run = self.root / "demo/run"
        self.report = self.run / "report"
        self.row = dict(
            job=next(iter(read_json(self.run / "plan.json")["jobs"])),
            property="solubility",
            evidence="measured",
            value="low",
            unit="category",
            context="synthetic",
            source="fixture",
            replicate="first",
        )

    def report_files(self):
        return {p.name: p.read_bytes() for p in self.report.iterdir() if p.is_file()}

    def check_endpoint(self, prop, prediction, measurement):
        """Round-trip two synthetic observations on deliberately distinct scales."""
        from designchord.results import collect

        pair = [
            dict(
                self.row,
                property=prop,
                evidence=kind,
                value=value,
                unit=unit,
                context=context,
                source=source,
            )
            for kind, (value, unit), context, source in (
                ("predicted", prediction, "synthetic model domain", "fixture-model-v2"),
                ("measured", measurement, "synthetic assay conditions", "fixture-assay"),
            )
        ]
        before = self.report_files()
        table(self.file, COLUMNS, pair)
        stats = collect(self.run, biophysics=self.file)
        self.assertTrue(stats["synthetic"])
        with (self.report / "biophysics.tsv").open(encoding="utf-8", newline="") as handle:
            self.assertEqual(list(csv.DictReader(handle, delimiter="\t")), pair)
        coverage = {row["property"]: row for row in stats["biophysics"]["coverage"]}
        self.assertEqual(coverage[prop]["both"], 1)
        self.assertEqual(coverage[prop]["unreported"], stats["jobs"] - 1)
        for other, counts in coverage.items():
            if other != prop:
                self.assertEqual(counts["unreported"], stats["jobs"])
        for name in ("samples.tsv", "candidates.tsv", "shared.tsv", "recovery.tsv"):
            self.assertEqual((self.report / name).read_bytes(), before[name])

    def test_solubility_score_and_concentration(self):
        self.check_endpoint("solubility", ("0.700", "score"), ("1.20", "mg/mL"))

    def test_soluble_expression_includes_measured_zero(self):
        self.check_endpoint("soluble_expression", ("0.43", "score"), ("0", "percent"))

    def test_aggregation_score_and_assay_category(self):
        self.check_endpoint("aggregation", ("-0.2", "score"), ("detected", "category"))

    def test_thermal_stability_retains_units(self):
        self.check_endpoint("thermal_stability", ("52.4", "°C"), ("326.15", "K"))

    def test_oligomeric_state_preserves_discordant_labels(self):
        self.check_endpoint("oligomeric_state", ("monomer", "category"), ("dimer", "category"))

    def test_collect_preserves_structural_results_and_clears_stale_evidence(self):
        from designchord.io import read_json
        from designchord.results import collect

        before = self.report_files()
        self.assertIn(b"No biophysical observations", before["index.html"])
        table(self.file, COLUMNS, [self.row])
        stats = collect(self.run, biophysics=self.file)
        annotated = self.report_files()
        self.assertEqual(stats["biophysics"]["records"], 1)
        self.assertIn(b"Measured only", annotated["index.html"])
        self.assertIn(b"Solubility", annotated["index.html"])
        self.assertEqual(stats, read_json(self.report / "status.json"))
        self.assertIn(b"solubility\t3\t1\t0\t0\t2\n", annotated["biophysics_coverage.tsv"])
        for name in ("samples.tsv", "origins.tsv", "candidates.tsv", "shared.fasta", "retry.txt"):
            self.assertEqual(annotated[name], before[name])
        collect(self.run)
        self.assertEqual(self.report_files(), before)

    def test_invalid_annotation_leaves_previous_report_untouched(self):
        from designchord.results import collect

        table(self.file, COLUMNS, [self.row])
        collect(self.run, biophysics=self.file)
        before = self.report_files()
        table(self.file, COLUMNS, [dict(self.row, job="absent")])
        with self.assertRaisesRegex(ValueError, "Unknown job"):
            collect(self.run, biophysics=self.file)
        with self.assertRaisesRegex(ValueError, "outside"):
            collect(self.run, biophysics=self.report / "biophysics.tsv")
        self.assertEqual(self.report_files(), before)

    def test_cli_reads_archived_records_without_invoking_models(self):
        import contextlib
        import io
        from unittest.mock import patch

        from designchord.__main__ import main

        table(self.file, COLUMNS, [dict(self.row, context="<text>")])
        args = ["collect", "-o", str(self.run), "--biophysics", str(self.file)]
        with contextlib.redirect_stdout(io.StringIO()), patch("subprocess.run") as launch:
            self.assertEqual(main(args + ["--results", str(self.run / "af3")]), 0)
            launch.assert_not_called()
        self.assertNotIn("<text>", (self.report / "index.html").read_text())
        self.assertIn("<text>", (self.report / "biophysics.tsv").read_text())
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(args + ["--verification-config", "config", "--verification-input", "data"])
