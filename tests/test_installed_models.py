"""Opt-in integration check for two independently installed sequence models."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from designchord.io import read_json, save
from designchord.plan import prepare

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.environ.get("DC_TEST_BACKBONE"), "Set DC_TEST_BACKBONE to a test PDB")
class InstalledModelTests(unittest.TestCase):
    def test_two_engines_and_exact_intersection(self):
        config = read_json(ROOT / "examples/generation_cpu.json")
        generation = config["generation"]
        generation["backbones"] = [str(Path(os.environ["DC_TEST_BACKBONE"]).resolve())]
        adapter = generation["engines"][1]["command"]
        adapter[1] = str((ROOT / "examples" / adapter[1]).resolve())
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict(os.environ, CUDA_VISIBLE_DEVICES=""),
        ):
            folder = Path(folder)
            save(folder / "input.json", config)
            plan = prepare(folder / "input.json", folder / "both")
            self.assertEqual(plan["proposals"], 2)
            self.assertEqual({row["method"] for row in plan["origins"]}, {"proteinmpnn", "esm_if1"})
            self.assertEqual(len({row["reference"] for row in plan["origins"]}), 1)
            self.assertIn(len(plan["jobs"]), (1, 2))
            for job in plan["jobs"].values():
                self.assertEqual(len(job["methods"]), 3 - len(plan["jobs"]))
