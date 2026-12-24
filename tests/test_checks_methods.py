import json
import math
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from designchord.checks.labels import register
from designchord.checks.replicates import sensitivity
from designchord.checks.table import audit

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples/verification/checks"


class Registration(unittest.TestCase):
    def test_labels_do_not_open_inputs(self):
        with ExitStack() as stack:
            guards = [
                stack.enter_context(patch(n, side_effect=AssertionError(n)))
                for n in (
                    "builtins.open",
                    "io.open",
                    "os.open",
                    "os.stat",
                    "os.lstat",
                    "os.listdir",
                    "os.scandir",
                    "os.readlink",
                    "socket.socket",
                    "subprocess.Popen",
                )
            ]
            result = register("demo", "v1", ["item_A", "item_B"])
            for guard in guards:
                guard.assert_not_called()
        self.assertEqual(result["opened_inputs"], 0)
        self.assertEqual(result["count"], 2)
        self.assertFalse(result["content_verified"])
        self.assertFalse(result["inference_run"])

    def test_invalid_identifiers(self):
        for labels in (
            [],
            ["x", "x"],
            ["input.pdb"],
            ["../file"],
            ["file:///demo"],
            ["A/B"],
            [""],
            ["folder\\file"],
        ):
            with self.assertRaises(ValueError):
                register("demo", "v1", labels)

    def test_cli_no_input(self):
        p = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                str(ROOT / "designchord/checks/labels.py"),
                "--project",
                "demo",
                "--revision",
                "v1",
                "item_A",
                "item_B",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(
            json.loads(p.stdout),
            json.loads((EX / "labels_only.json").read_text()),
        )


class GeneralChecks(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)

    def new(self, name):
        cfg = json.loads((EX / (name + ".json")).read_text(encoding="utf8"))
        cfg.pop("sha256")
        for k in ("rows", "reference"):
            shutil.copyfile(EX / cfg[k], self.root / cfg[k])
        self.path = self.root / "config.json"
        self.cfg = cfg
        self.rows = self.root / cfg["rows"]
        self.save()

    def save(self):
        self.path.write_text(json.dumps(self.cfg))

    def test_unequal_repeats(self):
        s, rows = audit(EX / "demo.json")
        self.assertEqual(s["partition_units"], {"development": 2, "holdout": 2})
        self.assertEqual([r["recomputed"] for r in rows], [15, 25])
        self.assertEqual([r["raw_mean"] for r in rows], [41 / 3, 26])

    def test_split_leak(self):
        self.new("demo")
        self.rows.write_text(self.rows.read_text().replace("holdout\tC", "holdout\tA"))
        with self.assertRaisesRegex(ValueError, "split leakage"):
            audit(self.path)

    def test_empty_partition(self):
        self.new("demo")
        self.cfg["isolation"]["partitions"].append("test")
        self.save()
        with self.assertRaisesRegex(ValueError, "no rows"):
            audit(self.path)

    def test_independent_math(self):
        p = self.root / "rep.tsv"
        p.write_text("case\tbatch\tid\tobs\na\ta\t1\t1\na\ta\t2\t3\na\tb\t1\t5\na\tb\t2\t7\n")
        r = sensitivity(p, "case", "batch", "id", "obs")
        self.assertAlmostEqual(r["median_ratio"], 2 / math.sqrt(5 / 3))
        self.assertAlmostEqual(r["details"][0]["se_clusters"], 2)
        p.write_text(p.read_text() + "a\ta\t3\t3\n")
        with self.assertRaisesRegex(ValueError, "balanced"):
            sensitivity(p, "case", "batch", "id", "obs")

    def test_zero_variation(self):
        p = self.root / "rep.tsv"
        p.write_text("case\tbatch\tid\tobs\na\ta\t1\t0\na\ta\t2\t0\na\tb\t1\t0\na\tb\t2\t0\n")
        self.assertIsNone(sensitivity(p, "case", "batch", "id", "obs")["median_ratio"])

    def test_exit_status_and_output_protection(self):
        self.new("demo")
        cmd = [
            sys.executable,
            "-I",
            "-B",
            str(ROOT / "designchord/checks/table.py"),
            str(self.path),
            "--out",
            str(self.root / "run"),
        ]
        ref = self.root / self.cfg["reference"]
        ref.write_text(ref.read_text().replace("reading\t15", "reading\t16"))
        self.assertEqual(subprocess.run(cmd, capture_output=True, check=False).returncode, 2)
        content = (self.root / "run/summary.json").read_text()
        self.assertEqual(json.loads(content)["differences"], 1)
        self.assertEqual(subprocess.run(cmd, capture_output=True, check=False).returncode, 1)
        self.assertEqual((self.root / "run/summary.json").read_text(), content)
