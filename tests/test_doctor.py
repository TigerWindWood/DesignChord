"""Smoke tests for offline installs and the optional data-only AF3 probe."""

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from designchord.__main__ import main
from designchord.io import read_json, save

HERE = Path(__file__).resolve().parent


class DoctorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="doctor test ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cfg = self.root / "af3.json"
        self.out = self.root / "result"
        self.opts = {"command": [sys.executable, str(HERE / "fake_af3.py")], "mode": "search"}

    def call(self, *args, rc=0):
        save(self.cfg, {"af3": self.opts})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            status = main(["doctor", *map(str, args)])
        self.assertEqual(status, rc, buf.getvalue())
        return buf.getvalue()

    def test_optional_external_tools(self):
        with patch.dict(os.environ, PATH=""):
            self.assertIn("optional, unavailable", self.call())
            self.assertIn("requires --config", self.call("--af3-cpu-test", self.out, rc=1))

    def test_static_paths_run_no_commands(self):
        self.opts.update(db_dir="${DC_DATABASE}", model_dir=".")
        with patch.dict(os.environ, DC_DATABASE=str(self.root)), patch("subprocess.run") as run:
            self.assertIn("Static checks only", self.call("-c", self.cfg))
            run.assert_not_called()

    def test_missing_directory_or_program(self):
        self.opts["command"][0] = str(self.root / "missing")
        self.assertIn("executable unavailable", self.call("-c", self.cfg, rc=1))
        self.opts["command"] = [sys.executable, "missing.py"]
        self.assertIn("Unreadable AF3 script", self.call("-c", self.cfg, rc=1))
        self.opts["command"] = [sys.executable]
        self.opts.update(db_dir="absent")
        self.assertIn("Unreadable db_dir", self.call("-c", self.cfg, rc=1))
        (self.root / "absent").mkdir()
        self.assertIn("Empty db_dir", self.call("-c", self.cfg, rc=1))

    def test_data_only_round_trip_does_not_reuse_a_directory(self):
        args = ("-c", self.cfg, "--af3-cpu-test", self.out)
        self.assertIn("round trip passed", self.call(*args))
        data = read_json(self.out / "input.json")
        self.assertEqual(data["modelSeeds"], [1])
        p = data["sequences"][0]["protein"]
        self.assertEqual((p["unpairedMsa"], p["pairedMsa"], p["templates"]), ("", "", []))
        self.assertFalse(list(self.out.rglob("*.cif")))
        self.assertIn("File exists", self.call(*args, rc=1))

    def test_errors_and_missing_output_fail(self):
        self.opts.update(extra_args=["--fail=yes"])
        args = ("-c", self.cfg, "--af3-cpu-test")
        self.assertIn("status 17", self.call(*args, self.out, rc=1))
        self.assertTrue((self.out / "runner.log").exists())
        self.opts = {"command": [sys.executable, "-c", "pass"]}
        self.assertIn("_data.json", self.call(*args, self.root / "missing", rc=1))
