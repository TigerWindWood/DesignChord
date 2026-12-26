"""Plan construction, adapters and conservative method counting."""

import contextlib
import csv
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from designchord.__main__ import main
from designchord.io import command, read_json, save
from designchord.plan import load_plan, prepare, sampling_summary, validate_input
from designchord.results import collect
from designchord.runner import build_args

HERE = Path(__file__).resolve().parent
EXAMPLES = HERE.parent / "examples"


def records(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


class PlanTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="dc test ")
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        config_home = self.dir / "config"
        self.defaults = config_home / "designchord" / "af3-defaults.json"
        env = patch.dict(os.environ, XDG_CONFIG_HOME=str(config_home))
        env.start()
        self.addCleanup(env.stop)
        self.out = self.dir / "run"
        self.cfg = {"sources": [{"path": str(EXAMPLES / "proposals.tsv")}]}

    def plan(self):
        save(self.dir / "config.json", self.cfg)
        return prepare(self.dir / "config.json", self.out)

    def test_prediction_defaults(self):
        self.cfg["af3"] = {"command": ["predict"]}
        plan = self.plan()
        opts = plan["af3"]
        self.assertEqual(opts["seeds"], [1, 2, 3, 4, 5])
        self.assertEqual((opts["samples"], opts["recycles"]), (5, 10))
        for row in records(self.out / "jobs.tsv"):
            self.assertEqual(row["expected_samples"], "25")
            self.assertEqual(read_json(self.out / row["json"])["modelSeeds"], opts["seeds"])
        args = build_args(opts, "input.json", "output", False, True)
        self.assertIn("--num_diffusion_samples=5", args)
        self.assertIn("--num_recycles=10", args)

    def test_sampling_defaults_apply_per_field_and_are_frozen_in_the_plan(self):
        save(self.defaults, {"seeds": [11, 13], "samples": 3, "recycles": 4})
        self.cfg["af3"] = {"samples": 6}
        plan = self.plan()
        opts = plan["af3"]
        self.assertEqual(opts["seeds"], [11, 13])
        self.assertEqual((opts["samples"], opts["recycles"]), (6, 4))
        for row in records(self.out / "jobs.tsv"):
            self.assertEqual(row["expected_samples"], "12")
        save(self.defaults, {"recycles": 8})
        self.assertEqual(load_plan(self.out), plan)

    def test_native_seeds_supersede_user_defaults(self):
        save(self.defaults, {"seeds": [11], "samples": 3})
        self.cfg["sources"] = [{"path": str(EXAMPLES / "native_jobs/example.json")}]
        plan = self.plan()
        self.assertEqual(plan["jobs"]["example_pair"]["seeds"], [7, 23])
        self.assertEqual(plan["af3"]["recycles"], 10)
        self.assertEqual(records(self.out / "jobs.tsv")[0]["expected_samples"], "6")

    def test_reject_invalid_or_executable_defaults(self):
        for invalid in [
            {"seeds": [1, 1]},
            {"samples": -1},
            {"recycles": False},
            {"command": ["predict"]},
            {"extra_args": []},
            [],
        ]:
            save(self.defaults, invalid)
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "af3-defaults"):
                self.plan()
        self.defaults.write_text("{")
        with self.assertRaisesRegex(ValueError, "af3-defaults"):
            self.plan()

    def test_default_config_location(self):
        with patch.dict(os.environ, HOME=str(self.dir), XDG_CONFIG_HOME=""):
            save(self.dir / ".config/designchord/af3-defaults.json", {"samples": 8})
            opts = self.plan()["af3"]
        self.assertEqual(opts["samples"], 8)
        self.assertEqual(opts["seeds"], [1, 2, 3, 4, 5])

    def test_sampling_summary_uses_job_seeds_in_cli_and_report(self):
        self.cfg["sources"].append({"path": str(EXAMPLES / "native_jobs/example.json")})
        self.cfg["af3"] = {"seeds": [9], "samples": 1, "recycles": 4}
        path = self.dir / "config.json"
        save(path, self.cfg)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(main(["prepare", "-c", str(path), "-o", str(self.out)]), 0)
        summary = "The plan specifies 1 to 2 seeds per input, 1 sample per seed and 4 recycles."
        self.assertIn(summary, buf.getvalue())
        save(self.defaults, {"recycles": 9})
        collect(self.out)
        self.assertIn(summary, (self.out / "report/index.html").read_text())

    def test_sampling_summary_does_not_infer_modern_defaults_for_older_plans(self):
        plan = {"jobs": {"example": {"seeds": [0]}}, "af3": {"samples": 2}}
        self.assertEqual(
            sampling_summary(plan),
            "The plan specifies 1 seed per input, 2 samples per seed and the predictor's "
            "default recycle count.",
        )
        plan["jobs"].clear()
        self.assertEqual(sampling_summary(plan), "")

    def test_preserve_virtual_environment_executable(self):
        path = self.dir / "env/bin/python"
        path.parent.mkdir(parents=True)
        path.symlink_to(sys.executable)
        self.assertEqual(command(["./env/bin/python"], self.dir), [str(path)])
        self.assertEqual(command([str(path)], self.dir), [str(path)])

    def test_fasta_same_method_different_case(self):
        (self.dir / "a.fa").write_text(">x one\nacde\nfg\n>y\nACDEFG\n")
        self.cfg["sources"] = [{"path": "a.fa", "method": label} for label in ["MPNN", "mpnn"]]
        plan = self.plan()
        self.assertEqual(len(plan["origins"]), 4)
        self.assertEqual(len(plan["jobs"]), 1)
        job = next(iter(plan["jobs"].values()))
        self.assertEqual(job["methods"], ["mpnn"])
        self.assertFalse(job["data_pipeline"])
        self.assertEqual(job["proteins"], {"A": "ACDEFG"})

    def test_shared_only(self):
        self.cfg["shared_only"] = True
        plan = self.plan()
        self.assertEqual((plan["proposals"], plan["distinct_inputs"]), (3, 2))
        self.assertEqual(len(plan["jobs"]), 1)
        self.assertEqual(len(list((self.out / "inputs").glob("*.json"))), 1)
        self.assertEqual(len(records(self.out / "origins.tsv")), 3)
        self.assertEqual(sum(int(r["selected"]) for r in records(self.out / "support.tsv")), 1)
        self.assertEqual(load_plan(self.out), plan)

    def test_empty_intersection_is_valid(self):
        self.cfg.update(shared_only=True, min_methods=3)
        self.assertEqual(len(self.plan()["jobs"]), 0)
        self.assertEqual(collect(self.out)["samples_expected"], 0)
        self.assertIn("No inputs met", (self.out / "report/index.html").read_text())

    def test_proteindj_csv(self):
        p = self.dir / "results"
        p.mkdir()
        (p / "all_designs.csv").write_text(
            "description,fold_id,seq_id,sequence\nfold_1,1,,\nfold_1_seq_2,1,2,ACDEFG\n"
        )
        self.cfg["sources"] = [{"path": ".", "method": "pdj_run"}]
        p = self.plan()
        self.assertEqual(len(p["origins"]), 1)
        self.assertEqual(p["origins"][0]["id"], "fold_1_seq_2")

    def test_native_chain_ids_and_seeds(self):
        data = read_json(EXAMPLES / "native_jobs/example.json")
        data["sequences"] = data["sequences"][:1]
        data["sequences"][0]["protein"]["id"] = ["A", "B"]
        save(self.dir / "native.json", data)
        self.cfg = {"sources": [{"path": "native.json"}], "af3": {"seeds": [99], "mode": "search"}}
        job = self.plan()["jobs"]["example_pair"]
        self.assertEqual(job["seeds"], [7, 23])
        self.assertEqual(job["proteins"], {"A": "ACDEFG", "B": "ACDEFG"})
        self.assertFalse(job["data_pipeline"])

    def test_af3_import_without_method_cannot_vote(self):
        data = read_json(EXAMPLES / "native_jobs/example.json")
        data["sequences"] = data["sequences"][:1]
        self.cfg["af3"] = {"seeds": [1]}
        data["modelSeeds"] = [1]
        save(self.dir / "native.json", data)
        (self.dir / "input.fa").write_text(">x\nACDEFG\n")
        self.cfg["sources"] = [{"path": "input.fa", "method": "model"}, {"path": "native.json"}]
        plan = self.plan()
        self.assertEqual(plan["jobs"]["example_pair"]["methods"], ["model"])
        self.assertEqual(len(plan["origins"]), 2)

    def test_same_sequence_different_prediction_context(self):
        data = read_json(EXAMPLES / "native_jobs/example.json")
        data["sequences"] = data["sequences"][:1]
        self.cfg["af3"] = {"seeds": [1]}
        data["modelSeeds"] = [1]
        data["sequences"][0]["protein"]["unpairedMsa"] = ">x\nACDEFG\n"
        save(self.dir / "native.json", data)
        self.cfg["sources"].append({"path": "native.json"})
        self.assertEqual(len(self.plan()["jobs"]), 3)

    def test_native_external_assets_are_checked(self):
        data = read_json(EXAMPLES / "native_jobs/example.json")
        data["version"] = 3
        protein = data["sequences"][0]["protein"]
        del protein["unpairedMsa"]
        protein["unpairedMsaPath"] = "msa.a3m"
        save(self.dir / "input.json", data)
        (self.dir / "msa.a3m").write_text(">q\nACDEFG\n")
        self.cfg["sources"] = [{"path": "input.json"}]
        job = self.plan()["jobs"]["example_pair"]
        validate_input(self.out, job)
        (self.dir / "msa.a3m").write_text("changed")
        with self.assertRaisesRegex(ValueError, "External input changed"):
            validate_input(self.out, job)

    def test_reject_conflicting_names(self):
        data = read_json(EXAMPLES / "native_jobs/example.json")
        save(self.dir / "input1.json", data)
        data["modelSeeds"] = [55]
        save(self.dir / "input2.json", data)
        self.cfg["sources"] = [{"path": "input1.json"}, {"path": "input2.json"}]
        with self.assertRaisesRegex(ValueError, "same name"):
            self.plan()

    def test_reject_bad_settings(self):
        for invalid in [
            {"samples": 0},
            {"recycles": 0},
            {"recycles": True},
            {"seeds": [3, 3]},
            {"seeds": [True]},
            {"extra_args": ["--num_recycles=9"]},
            {"samples_per_seed": 1},
        ]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.cfg["af3"] = invalid
                self.plan()

    def test_refuse_plan_edits_or_overwrite(self):
        plan = self.plan()
        with self.assertRaisesRegex(ValueError, "not empty"):
            self.plan()
        plan["min_methods"] = 9
        save(self.out / "plan.json", plan)
        with self.assertRaisesRegex(ValueError, "Plan changed"):
            load_plan(self.out)

    def test_adapters_keep_samples_drop_native(self):
        mock = [sys.executable, str(HERE / "fake_generation.py")]
        self.cfg = {
            "generation": {
                "rfdiffusion": {"command": mock + ["rf"], "length": 6, "count": 1},
                "engines": [
                    {"name": "proteinmpnn", "command": mock + ["mpnn"], "count": 2},
                    {"name": "esm_if1", "command": mock + ["if1"]},
                ],
            }
        }
        plan = self.plan()
        self.assertEqual(len(plan["origins"]), 3)
        self.assertEqual(len(plan["jobs"]), 1)
        job = next(iter(plan["jobs"].values()))
        self.assertEqual(job["proteins"], {"A": "GACDEF"})
        self.assertEqual(job["methods"], ["esm_if1", "proteinmpnn"])
        self.assertTrue(all(o["reference"] for o in plan["origins"]))
