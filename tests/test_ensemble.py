"""Reference ensembles must use corresponding residues throughout."""

import csv
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "compare_ensemble.py"


def backbone(z, third="GLY"):
    return (
        "ATOM      1  CA  GLY A   1       0.000   0.000   0.000  1.00 50.00           C\n"
        "ATOM      2  CA  ALA A   2       3.800   0.000   0.000  1.00 50.00           C\n"
        f"ATOM      3  CA  {third} A   3       3.800   3.800{z:8.3f}  1.00 50.00           C\n"
    )


class EnsembleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "result"
        self.model = self.root / "prediction.pdb"
        self.model.write_text(backbone(0, "ALA") + "END\n")
        self.ensemble = self.root / "ensemble.pdb"
        self.ensemble.write_text(
            f"MODEL        1\n{backbone(3)}ENDMDL\nMODEL        2\n{backbone(0)}ENDMDL\nEND\n"
        )

    def launch(self, *models):
        return subprocess.run(
            [sys.executable, SCRIPT, "--ensemble", self.ensemble, "--out", self.out, *models],
            capture_output=True,
            text=True,
        )

    def test_all_models_and_distinct_sequence(self):
        result = self.launch(self.model)
        self.assertEqual(result.returncode, 0, result.stderr)
        with (self.out / "summary.tsv").open() as f:
            (row,) = csv.DictReader(f, delimiter="\t")
        self.assertEqual((row["n"], row["nearest"]), ("2", "2"))
        self.assertEqual(float(row["min_A"]), 0)
        self.assertAlmostEqual(float(row["median_A"]), float(row["max_A"]) / 2, places=4)
        self.assertEqual(len((self.out / "per_conformer.tsv").read_text().splitlines()), 3)
        self.assertNotEqual(self.launch(self.model).returncode, 0)

    def test_mixed_reference(self):
        self.ensemble.write_text(self.ensemble.read_text().replace("GLY", "SER", 1))
        self.assertIn("Residue identities", self.launch(self.model).stderr)
        self.assertFalse(self.out.exists())

    def test_duplicate_names(self):
        self.assertIn("unique model filenames", self.launch(self.model, self.model).stderr)
        self.assertFalse(self.out.exists())

    def test_length_mismatch(self):
        self.model.write_text("\n".join(backbone(0).splitlines()[:2]) + "\nEND\n")
        self.assertIn("CA counts differ", self.launch(self.model).stderr)
        self.assertFalse(self.out.exists())
