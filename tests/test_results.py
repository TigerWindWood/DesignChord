"""Checks for partial, stale, compressed, ambiguous and inconsistent AF3 outputs."""

import contextlib
import csv
import io
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
import zstandard

from designchord.__main__ import main
from designchord.demo import fixtures, synthetic_cif
from designchord.io import read_json, save
from designchord.plan import prepare
from designchord.results import collect
from designchord.structure import rmsd

HERE = Path(__file__).resolve().parent


def table(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


class PredictionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.out = self.dir / "run"
        self.report = self.out / "report"
        synthetic_cif(self.dir / "ref.cif", {"A": "ACDEFG"})
        save(
            self.dir / "cfg.json",
            {
                "sources": [
                    {"path": str(HERE.parent / "examples/proposals.tsv"), "reference": "ref.cif"}
                ],
                "shared_only": True,
                "af3": {"seeds": [7, 23], "samples": 2},
            },
        )
        self.plan = prepare(self.dir / "cfg.json", self.out)
        self.job = next(iter(self.plan["jobs"].values()))
        self.name = self.job["job"]
        fixtures(self.out / "af3", self.job, 2)
        self.folder = self.out / "af3" / self.name
        self.first = self.folder / "seed-7_sample-0"
        self.cif = next(self.first.glob("*.cif"))
        self.summary = next(self.first.glob("*.json"))
        self.rank = next(self.folder.glob("*.csv"))

    def assert_invalid(self, reason):
        stats = collect(self.out)
        self.assertEqual((stats["complete"], stats["shared"]), (0, 0))
        self.assertEqual((self.report / "retry.txt").read_text().strip(), self.name)
        self.assertEqual((self.report / "shared.fasta").read_text(), "")
        row = table(self.report / "candidates.tsv")[0]
        self.assertEqual(row["status"], "invalid")
        self.assertEqual(row["shared"], "0")
        self.assertEqual(row["best_model"], "")
        self.assertIn(reason, row["error"])

    def test_top_copy_ignored_and_monomer_has_no_iptm(self):
        s = collect(self.out)
        self.assertEqual((s["complete"], s["shared"], s["samples_valid"]), (1, 1, 4))
        self.assertTrue(s["synthetic"])
        self.assertIn("Synthetic demo", (self.report / "index.html").read_text())
        row = table(self.report / "shared.tsv")[0]
        self.assertEqual(
            (row["median_ptm"], row["median_iptm"], row["best_seed"]), ("0.625", "", "23")
        )
        self.assertEqual(len(table(self.report / "recovery.tsv")), 4)
        self.assertEqual(
            [r["median_ca_rmsd_angstrom"] for r in table(self.report / "origins.tsv")],
            ["0.0", "0.0"],
        )
        self.assertIn("ACDEFG", (self.report / "shared.fasta").read_text())

    def test_external_multichain_and_case(self):
        data = read_json(HERE.parent / "examples/native_jobs/example.json")
        data["name"] = "NativePair"
        save(self.dir / "pair.json", data)
        save(self.dir / "import.json", {"sources": [{"path": "pair.json"}], "af3": {"samples": 1}})
        root = self.dir / "existing"
        plan = prepare(self.dir / "import.json", root)
        fixtures(self.dir / "results", dict(plan["jobs"]["NativePair"], job="nativepair"), 1)
        s = collect(root, self.dir / "results")
        self.assertEqual(s["samples_valid"], 2)
        self.assertEqual(table(root / "report/candidates.tsv")[0]["median_iptm"], "0.62")

    def test_missing_sample_clears_stale_shortlist(self):
        collect(self.out)
        shutil.rmtree(self.first)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["collect", "-o", str(self.out)]), 2)
        self.assertEqual(len(table(self.report / "shared.tsv")), 0)
        row = table(self.report / "candidates.tsv")[0]
        self.assertEqual(
            (row["valid"], row["status"], row["seeds_complete"]), ("3", "incomplete", "1")
        )

    def test_root_winner_alone_is_missing(self):
        for p in self.folder.glob("seed-*"):
            shutil.rmtree(p)
        self.assertEqual(collect(self.out)["samples_valid"], 0)
        self.assertEqual(table(self.report / "candidates.tsv")[0]["status"], "missing")

    def test_extra_sample(self):
        (self.folder / "seed-7_sample-2").mkdir()
        self.assert_invalid("Unplanned sample")

    def test_duplicate_files(self):
        shutil.copyfile(self.cif, self.first / "model.cif")
        self.assert_invalid("got 2")

    def test_legacy_zst(self):
        for p, name in [
            (self.cif, "model.cif.zst"),
            (self.summary, "summary_confidences.json.zst"),
        ]:
            (self.first / name).write_bytes(zstandard.ZstdCompressor().compress(p.read_bytes()))
            p.unlink()
        self.rank.rename(self.folder / "ranking_scores.csv")
        self.assertEqual(collect(self.out)["complete"], 1)

    def test_damaged_compression(self):
        self.cif.unlink()
        (self.first / "model.cif.zst").write_bytes(b"invalid")
        self.assert_invalid("zstd")

    def test_wrong_chain(self):
        synthetic_cif(self.cif, {"B": "ACDEFG"})
        self.assert_invalid("chain IDs")

    def test_wrong_sequence(self):
        synthetic_cif(self.cif, {"A": "ACDEFA"})
        self.assert_invalid("sequence mismatch")

    def test_nonfinite_confidence(self):
        self.summary.write_text(self.summary.read_text().replace('"ptm": 0.6', '"ptm": NaN'))
        self.assert_invalid("ptm")

    def test_full_precision_csv_breaks_rounded_tie(self):
        data = read_json(self.summary)
        data["ranking_score"] = 0.65
        save(self.summary, data)
        self.rank.write_text(
            self.rank.read_text().replace("7,0,0.6", "7,0,0.649").replace("23,1,0.65", "23,1,0.654")
        )
        self.assertEqual(collect(self.out)["complete"], 1)
        self.assertEqual(table(self.report / "shared.tsv")[0]["best_score"], "0.654")

    def test_output_metadata_seeds(self):
        save(self.folder / (self.name + "_data.json"), {"name": self.name, "modelSeeds": [42]})
        self.assert_invalid("different job name or seeds")

    def test_ranking_disagrees(self):
        self.rank.write_text(self.rank.read_text().replace("7,0,0.6", "7,0,0.3"))
        self.assert_invalid("disagrees")

    def test_duplicate_ranking_row(self):
        self.rank.write_text(self.rank.read_text() + "7,0,0.6\n")
        self.assert_invalid("Unexpected ranking")

    def test_stale_receipt(self):
        save(self.folder / ".designchord.json", {"plan_id": "unrelated"})
        self.assert_invalid("another run")

    def test_input_mismatch(self):
        save(self.out / "inputs" / (self.name + ".json"), {})
        self.assert_invalid("Input changed")

    def test_kabsch_excludes_mirror_images(self):
        x = np.array([[0.0, 0, 0], [1, 0, 0], [0, 2, 0], [0, 0, 3]])
        y = x @ np.array([[0, 1, 0], [-1, 0, 0], [0, 0, 1]]) + 3
        self.assertAlmostEqual(rmsd(x, y), 0)
        self.assertGreater(rmsd(x, -y), 0.1)
