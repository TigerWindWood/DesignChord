"""Run the process boundary with an external Python test double."""

import sys
import tempfile
import unittest
from pathlib import Path

from designchord.io import lock, read_json, save
from designchord.plan import prepare
from designchord.results import collect
from designchord.runner import run_job

HERE = Path(__file__).resolve().parent


class WorkerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="worker dir ")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.out = self.dir / "run"
        self.cfg = {
            "sources": [{"path": str(HERE.parent / "examples/proposals.tsv")}],
            "shared_only": True,
            "af3": {
                "command": [sys.executable, str(HERE / "fake_af3.py")],
                "samples": 2,
                "mode": "search",
                "seeds": [4],
                "recycles": 2,
            },
        }

    def prepare_plan(self):
        save(self.dir / "config.json", self.cfg)
        self.plan = prepare(self.dir / "config.json", self.out)
        self.name = next(iter(self.plan["jobs"]))
        self.target = self.out / "af3" / self.name

    def run_one(self, stage="auto", retry=False):
        return run_job(self.out, self.plan, self.name, stage, retry)

    def test_split_resume_and_retry(self):
        self.prepare_plan()
        with self.assertRaisesRegex(ValueError, "Missing features"):
            self.run_one("inference")
        self.run_one("features")
        self.run_one("inference")
        self.assertEqual(self.run_one(), "verified existing output")
        self.assertEqual(collect(self.out)["samples_valid"], 2)
        invocations = list(self.out.glob("attempts/*/*/invocation.json"))
        self.assertEqual(len(invocations), 2)
        cmd = next(read_json(p)["argv"] for p in invocations if p.parent.name.startswith("af3-"))
        self.assertIn("--run_data_pipeline=false", cmd)
        self.assertIn("--num_diffusion_samples=2", cmd)
        self.assertIn("--num_recycles=2", cmd)
        next(self.target.glob("seed-*/*.cif")).unlink()
        with self.assertRaisesRegex(ValueError, "--retry"):
            self.run_one()
        self.run_one(retry=True)
        self.assertTrue(list(self.out.glob("attempts/*/*/previous")))
        self.assertEqual(collect(self.out)["complete"], 1)

    def test_changed_features(self):
        self.prepare_plan()
        self.run_one("features")
        path = next(self.out.glob("features/*/*_data.json"))
        path.write_text(path.read_text() + " ")
        with self.assertRaisesRegex(ValueError, "Cached features changed"):
            self.run_one("inference")
        self.assertFalse(self.target.exists())

    def test_upstream_failure(self):
        self.cfg["af3"]["extra_args"] = ["--fail=yes"]
        self.prepare_plan()
        with self.assertRaisesRegex(RuntimeError, "status 17"):
            self.run_one()
        self.assertFalse(self.target.exists())
        self.assertTrue(list(self.out.glob("attempts/*/*/runner.log")))

    def test_lock(self):
        self.prepare_plan()
        with (
            lock(self.out / ".locks" / (self.name + ".lock")),
            self.assertRaisesRegex(RuntimeError, "Already running"),
        ):
            self.run_one()

    def test_msa_free_skips_features(self):
        self.cfg["af3"]["mode"] = "msa_free"
        self.prepare_plan()
        self.assertEqual(self.run_one("features"), "input already prepared")
        self.assertFalse((self.out / "features").exists())
        self.run_one("inference")
        self.assertEqual(collect(self.out)["complete"], 1)
