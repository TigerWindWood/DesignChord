import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from designchord.checks.table import audit

EXAMPLES = Path(__file__).resolve().parents[1] / "examples/verification/checks"


class Checks(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        for x in EXAMPLES.glob("demo*"):
            shutil.copy(x, self.root / x.name)
        self.path = self.root / "demo.json"
        self.cfg = json.loads(self.path.read_text())
        self.rowfile = self.root / self.cfg["rows"]
        self.reffile = self.root / self.cfg["reference"]

    def read(self, p):
        with p.open() as f:
            return list(csv.reader(f, delimiter="\t"))

    def write(self, p, rows, lock=False):
        if not lock:
            self.cfg.pop("sha256", None)
        self.path.write_text(json.dumps(self.cfg))
        with p.open("w", newline="") as f:
            csv.writer(f, delimiter="\t", lineterminator="\n").writerows(rows)

    def test_archive(self):
        s, _ = audit(self.path)
        self.assertEqual((s["rows"], s["groups"], s["checks"], s["differences"]), (7, 2, 2, 0))

    def test_order_independent(self):
        original = audit(self.path)[1]
        rows = self.read(self.rowfile)
        self.write(self.rowfile, [rows[0]] + rows[1:][::-1])
        self.assertEqual(audit(self.path)[1], original)

    def test_duplicated(self):
        rows = self.read(self.rowfile)
        self.write(self.rowfile, rows + [rows[1]])
        with self.assertRaisesRegex(ValueError, "duplicate record"):
            audit(self.path)

    def test_missing(self):
        self.write(self.rowfile, self.read(self.rowfile)[:-1])
        with self.assertRaisesRegex(ValueError, "expected 7"):
            audit(self.path)

    def test_missing_column(self):
        self.write(self.rowfile, [r[1:] for r in self.read(self.rowfile)])
        with self.assertRaisesRegex(ValueError, "missing columns"):
            audit(self.path)

    def test_mismatch(self):
        rows = self.read(self.rowfile)
        del self.cfg["isolation"]
        rows[1][0] = "unknown"
        self.write(self.rowfile, rows)
        with self.assertRaisesRegex(ValueError, "undeclared group"):
            audit(self.path)

    def test_bad_num(self):
        rows = self.read(self.rowfile)
        for v in ["NaN", "", "inf", "1e500"]:
            rows[1][rows[0].index("reading")] = v
            self.write(self.rowfile, rows)
            with self.assertRaises(ValueError):
                audit(self.path)

    def test_frozen_copy(self):
        rows = self.read(self.rowfile)
        rows[1][-1] = "other"
        self.write(self.rowfile, rows, True)
        with self.assertRaisesRegex(ValueError, "hash differs"):
            audit(self.path)

    def test_false_total(self):
        ref = self.read(self.reffile)
        ref[1][-1] = "0.456123"
        self.write(self.reffile, ref)
        self.assertEqual(audit(self.path)[0]["differences"], 1)

    def test_duplicate_reference(self):
        r = self.read(self.reffile)
        self.write(self.reffile, r + [r[1]])
        with self.assertRaisesRegex(ValueError, "duplicate or unknown"):
            audit(self.path)

    def test_levels(self):
        self.cfg["levels"] = [["attempt"], ["attempt"]]
        self.path.write_text(json.dumps(self.cfg))
        with self.assertRaisesRegex(ValueError, "levels must cover"):
            audit(self.path)

    def test_public_snapshot(self):
        s, r = audit(EXAMPLES.parent / "proteingym/public.json")
        self.assertEqual(
            (s["rows"], s["missing_values"], s["checks"], s["differences"]),
            (21049, 17, 97, 0),
        )
        self.assertEqual(sum(abs(x["recomputed"] - x["raw_mean"]) > 0.01 for x in r), 80)


if __name__ == "__main__":
    unittest.main()
