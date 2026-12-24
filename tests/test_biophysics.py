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
