"""Use tiny local files in place of a real Conda package cache."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "conda_cache.py"


class CacheTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="cache path ")
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        (self.path / "conda-meta").mkdir()
        self.out = self.path / "local.explicit"
        self.write("a", ["b >=1", "__glibc >=2"])
        self.write("b", ["a"])

    def write(self, name, deps):
        data = name.encode()
        fn = name + ".conda"
        (self.path / fn).write_bytes(data)
        record = dict(name=name, fn=fn, sha256=hashlib.sha256(data).hexdigest(), depends=deps)
        (self.path / "conda-meta" / (name + ".json")).write_text(json.dumps(record))

    def manifest(self, *names):
        return subprocess.run(
            [
                sys.executable,
                SCRIPT,
                "--prefix",
                self.path,
                "--cache",
                self.path / "empty",
                "--cache",
                self.path,
                "--out",
                self.out,
                *names,
            ],
            capture_output=True,
            text=True,
        )

    def test_uses_compatible_local_archives_once(self):
        self.write("unused", [])
        result = self.manifest("a", "a")
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = ["@EXPLICIT", (self.path / "a.conda").as_uri(), (self.path / "b.conda").as_uri()]
        self.assertEqual(self.out.read_text().splitlines(), expected)
        self.assertNotEqual(self.manifest("a").returncode, 0)

    def test_missing_and_corrupt_archives_are_never_exported(self):
        self.assertIn("Missing Conda record", self.manifest("missing").stderr)
        (self.path / "b.conda").write_bytes(b"unexpected")
        self.assertIn("SHA-256 mismatch", self.manifest("a").stderr)
        (self.path / "b.conda").unlink()
        self.assertIn("Missing archive", self.manifest("a").stderr)
        self.assertFalse(self.out.exists())
