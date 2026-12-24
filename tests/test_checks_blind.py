import json
import subprocess
import sys
import unittest
from pathlib import Path

from designchord.checks.blind import check_record, unique_keys

ROOT = Path(__file__).resolve().parents[1]


class BlindRecord(unittest.TestCase):
    def setUp(self):
        self.demo = json.loads(
            (ROOT / "examples/verification/checks/receipt_demo.json").read_text()
        )
        self.anchor = check_record(self.demo)["fingerprint"]

    def test_replay(self):
        d = check_record(dict(reversed(list(self.demo.items()))), self.anchor)
        self.assertEqual(d["metadata"], "unchanged")
        self.assertFalse(d["source_verified"])
        self.assertEqual(d["outcome"], "not_evaluated")

    def test_replacement(self):
        for key, new in [
            ("revision", "v2"),
            ("protocol_digest", "a" * 64),
            ("results_digest", "b" * 64),
            ("labels", ["item_B", "item_A"]),
        ]:
            d = check_record({**self.demo, key: new}, self.anchor)
            self.assertEqual(d["metadata"], "changed")
            self.assertEqual(d["outcome"], "not_evaluated")

    def test_path_and_answers_rejected(self):
        for invalid in (
            {"answer": "A"},
            {"file": "obj.dat"},
            {"labels": ["local/file"]},
            {"protocol_digest": "?"},
        ):
            with self.assertRaises(ValueError):
                check_record({**self.demo, **invalid}, self.anchor)

    def test_duplicate_fields_rejected(self):
        with self.assertRaises(ValueError):
            json.loads('{"study":"a","study":"b"}', object_pairs_hook=unique_keys)

    def test_cli_codes(self):
        for expected, params in (
            (0, {}),
            (2, {"revision": "v2"}),
            (1, {"answer": "a"}),
        ):
            r = subprocess.run(
                [sys.executable, "-B", "-m", "designchord.checks.blind", "--anchor", self.anchor],
                cwd=ROOT,
                input=json.dumps({**self.demo, **params}),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r.returncode, expected)
            if expected == 0:
                self.assertEqual(json.loads(r.stdout)["metadata"], "unchanged")
