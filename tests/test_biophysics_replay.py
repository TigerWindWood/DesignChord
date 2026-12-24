"""Published summary statistics and synthetic missing-data counterexamples."""

import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from scripts import verify_biophysics as replay


class ArchivalTests(unittest.TestCase):
    def test_published_rows_share_a_test_population(self):
        self.assertEqual(
            replay.expression(), dict(shared_test_set=3100, reference_rows=12, discrepancies=0)
        )

    def test_mutated_reference_cannot_be_used(self):
        with tempfile.TemporaryDirectory() as d:
            file = Path(d) / "table.tsv"
            file.write_bytes(replay.EXPRESSION.read_bytes().replace(b"58.5", b"58.4"))
            with (
                patch.object(replay, "EXPRESSION", file),
                self.assertRaisesRegex(ValueError, "revision"),
            ):
                replay.expression()

    def test_unobserved_and_unequal_groups_have_different_denominators(self):
        rates = replay.sensitivity(
            {
                "a": Counter({"TRUE": 1, "FALSE": 3}),
                "b": Counter({"TRUE": 1}),
                "c": Counter({"": 2}),
            }
        )
        self.assertEqual((rates["registered"], rates["observed"], rates["missing"]), (7, 5, 2))
        self.assertEqual(rates["documented_positive_fraction"], 2 / 7)
        self.assertEqual(rates["observed_positive_fraction"], 2 / 5)
        self.assertEqual(rates["studies_with_data"], 2)
        self.assertEqual(rates["unweighted_study_mean"], 0.625)
        self.assertEqual(rates["leave_one_study_out_range"], [0.25, 1])

    def test_undefined_and_single_study_outcomes(self):
        with self.assertRaisesRegex(ValueError, "No observed"):
            replay.sensitivity({"a": Counter({"": 2})})
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            replay.sensitivity({"a": Counter({"unknown": 1})})
        rates = replay.sensitivity({"a": Counter({"FALSE": 2})})
        self.assertIsNone(rates["leave_one_study_out_range"])
        self.assertEqual(rates["observed_positive_fraction"], 0)
