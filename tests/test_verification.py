"""Exercise the delivery gate on frozen data and on re-manifested, isolated counterexamples."""

import contextlib
import csv
import hashlib
import io
import json
import os
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile, ZipInfo

from designchord.__main__ import main
from designchord.io import digest, read_json
from designchord.verification_delivery import deliver

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples/verification"
GAUGE = EXAMPLES / "instrument"


def rows(data, delimiter="\t"):
    return list(csv.DictReader(io.StringIO(data.decode()), delimiter=delimiter))


def encoded(records, delimiter="\t"):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, records[0].keys(), delimiter=delimiter, lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    return buf.getvalue().encode()


def manifest(files):
    return "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n"
        for name, data in sorted(files.items())
        if name != "SHA256SUMS"
    ).encode()


class Fixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.out = self.path / "out"

    def config(self, config):
        path = self.path / "task.json"
        path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
        return path

    def as_zip(self, files, update_manifest=True):
        if update_manifest:
            files["SHA256SUMS"] = manifest(files)
        path = self.path / "test-input.zip"
        with ZipFile(path, "w") as archive:
            for name, data in sorted(files.items()):
                # Writestr's wall clock would change the release-pin diagnostic on every replay.
                archive.writestr(ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0)), data)
        return path

    def rejects(self, report, code, file, field=None):
        self.assertEqual(report["status"], "FAIL")
        found = [
            i
            for i in report["issues"]
            if i["code"] == code and i["file"] == file and (field is None or i["field"] == field)
        ]
        self.assertTrue(found, (code, file, field, report["issues"][:8]))
        if log := os.environ.get("DC_QC_CASE_LOG"):
            with Path(log).open("a", encoding="utf-8") as f:
                f.write(json.dumps(dict(test=self.id(), **found[0]), ensure_ascii=False) + "\n")
        return found[0]


class InstrumentTests(Fixture):
    def setUp(self):
        super().setUp()
        self.cfg = read_json(GAUGE / "task-v2.json")
        self.files = {p.name: p.read_bytes() for p in (GAUGE / "data").iterdir()}

    def audit(self):
        return deliver(self.config(self.cfg), self.as_zip(self.files), self.out)

    def change(self, name, edit):
        data = rows(self.files[name], ",")
        edit(data)
        self.files[name] = encoded(data, ",")
        return self.audit()[0]

    def test_unknown_output_field_cannot_silently_skip_checks(self):
        self.cfg["other_outputs"] = self.cfg.pop("model_outputs")
        with self.assertRaisesRegex(ValueError, "model_outputs"):
            self.audit()

    def test_multi_origin_nested_unequal_replicates(self):
        audit, folder = deliver(GAUGE / "task-v2.json", GAUGE / "data", self.out)
        self.assertEqual(
            (audit["status"], audit["counts"]["origins"], audit["counts"]["candidates"]),
            ("PASS", 4, 3),
        )
        self.assertEqual(audit["counts"]["by_kind"], {"forecast": 3, "measurement": 12})
        self.assertEqual(audit["counts"]["model_outputs"], 3)
        self.assertEqual(len(rows((folder / "model_outputs.tsv").read_bytes())), 3)
        comp = rows((folder / "comparisons.tsv").read_bytes())
        value = next(
            r
            for r in comp
            if r["field"] == "measured_mm" and json.loads(r["key"]) == ["rack-A", "G01"]
        )
        self.assertEqual(Decimal(value["recomputed"]), Decimal("2.10"))
        self.assertEqual(
            {Decimal(r["delta"]) for r in comp if r["file"] == "review.csv"}, {Decimal(".01")}
        )
        self.assertEqual(sum(r["file"] == "review.csv" for r in comp), 12)
        normalized = rows((folder / "observations.tsv").read_bytes())
        self.assertEqual(
            [r["Length unit"] for r in normalized if r["kind"] == "measurement"], ["mm"] * 12
        )

    def test_missing_external_review(self):
        a = self.change("review.csv", lambda rs: rs.pop())
        self.rejects(a, "missing_key", "review.csv", "observation_key")

    def test_declared_subset_of_validation_units(self):
        self.cfg["validations"][0]["where"] = {"unit": "Q"}
        self.cfg["tables"]["review"]["where"] = {"unit": "Q"}
        a, _ = self.audit()
        self.assertEqual(a["status"], "PASS")
        self.assertEqual(a["records"]["validation_ledgers"][0]["linked_rows"], 3)

    def test_repeated_origin_across_ledgers(self):
        self.files["extra.csv"] = encoded(rows(self.files["source_log.csv"], ",")[:1], ",")
        self.cfg["tables"]["extra"] = dict(self.cfg["tables"]["source"], file="extra.csv")
        self.cfg["origins"].append(dict(self.cfg["origins"][0], table="extra"))
        a, _ = self.audit()
        self.rejects(a, "repeated_origin", "extra.csv", "target+generator+origin")

    def test_validation_disagreement_and_units(self):
        a = self.change("review.csv", lambda rs: rs[0].update(checked_mm="1.65"))
        i = self.rejects(a, "numeric_mismatch", "review.csv", "deviation")
        self.assertEqual((Decimal(i["delta"]), i["tolerance"]), (Decimal(".05"), "0.02"))

    def test_observed_unit_is_checked(self):
        a = self.change("readings.csv", lambda rs: rs[0].update({"Length unit": "inch"}))
        self.rejects(a, "unit_mismatch", "readings.csv", "Length unit")
        self.rejects(a, "incomplete_group", "published.csv", "measured_mm")

    def test_ambiguous_alternate_identifier(self):
        a = self.change("pieces.csv", lambda rs: rs[1].update(part=rs[0]["part"]))
        self.rejects(a, "duplicate_key", "pieces.csv", "part")
        self.rejects(a, "unresolved_entity", "forecasts.csv", "part")
        base = self.out / "report/verification/gauge-fixture/2.1.0"
        linked = rows(
            (
                base / "audits" / read_json(base / "latest.json")["run"] / "observations.tsv"
            ).read_bytes()
        )
        self.assertTrue(
            all(
                not r["candidate"]
                for r in linked
                if r["kind"] == "forecast" and r["part"] == "part01"
            )
        )

    def test_prior_version_observation(self):
        a = self.change("readings.csv", lambda rs: rs[0].update(rev="2.0.0"))
        self.rejects(a, "stale_record", "readings.csv", "rev")

    def test_merged_technical_and_independent_units(self):
        a = self.change("readings.csv", lambda rs: rs[3].update(coupon="P"))
        self.rejects(a, "duplicate_observation", "readings.csv")
        self.rejects(a, "missing_key", "readings.csv")

    def test_nonzero_exit_and_prior_delivery_preserved(self):
        good, original = self.audit()
        before = digest(original / "audit.json")
        self.assertEqual(good["status"], "PASS")
        self.change("published.csv", lambda rs: rs[0].update(measured_mm="1.15"))
        with contextlib.redirect_stdout(io.StringIO()):
            rc = main(
                [
                    "collect",
                    "--verification-config",
                    str(self.path / "task.json"),
                    "--verification-input",
                    str(self.path / "test-input.zip"),
                    "-o",
                    str(self.out),
                ]
            )
        self.assertEqual(rc, 2)
        marker = read_json(original.parent.parent / "latest.json")
        self.assertEqual(marker["status"], "FAIL")
        self.assertNotEqual(marker["run"], original.name)
        self.assertEqual(digest(original / "audit.json"), before)

    def test_task_definition_is_immutable_per_version(self):
        _, first = self.audit()
        self.cfg["task"]["definition"] += " (edited)"
        a, _ = self.audit()
        self.rejects(a, "task_version_conflict", "definition.json", "config_sha256")
        self.assertNotEqual(
            first, first.parent / read_json(first.parent.parent / "latest.json")["run"]
        )
        self.cfg["task"]["version"] = "2.2.0"
        for spec in self.cfg["tables"].values():
            if "task_version_field" in spec:
                name, field = spec["file"], spec["task_version_field"]
                rs = rows(self.files[name], ",")
                for row in rs:
                    row[field] = "2.2.0"
                self.files[name] = encoded(rs, ",")
        a, new = self.audit()
        self.assertEqual(a["status"], "PASS")
        self.assertTrue(new.is_relative_to(self.out / "report/verification/gauge-fixture/2.2.0"))

    def test_same_file_is_not_an_independent_ledger(self):
        self.cfg["validations"][0]["table"] = "readings"
        a, _ = self.audit()
        self.rejects(a, "validation_source_reused", "readings.csv", "sha256")

    def test_missing_primary_source_is_a_delivery_error(self):
        del self.files["forecasts.csv"]
        a, _ = self.audit()
        self.rejects(a, "missing_file", "forecasts.csv", "file")

    def test_actual_artifact_and_changed_bytes(self):
        self.files["measurements.txt"] = b"non-biological fixture\n"
        readings = rows(self.files["readings.csv"], ",")
        for row in readings:
            row.update(
                file="measurements.txt",
                sha=hashlib.sha256(self.files["measurements.txt"]).hexdigest(),
            )
        self.files["readings.csv"] = encoded(readings, ",")
        self.cfg["kinds"]["measurement"].update(artifact_path="file", artifact_hash="sha")
        a, folder = self.audit()
        self.assertEqual(a["status"], "PASS")
        record = next(
            r
            for r in rows((folder / "observations.tsv").read_bytes())
            if r["kind"] == "measurement"
        )
        self.assertEqual("artifact_hash_verified", record["evidence"])
        self.files["measurements.txt"] += b"changed"
        a, _ = self.audit()
        self.rejects(a, "mismatch", "readings.csv", "sha")

    def test_different_source_types_yield_identical_tables(self):
        config = GAUGE / "task-v2.json"
        first, folder = deliver(config, GAUGE / "data", self.out)
        second, zipped = self.audit()
        self.assertEqual(first["counts"], second["counts"])
        self.assertNotEqual(folder, zipped)
        for table in folder.glob("*.tsv"):
            self.assertEqual(table.read_bytes(), (zipped / table.name).read_bytes())
        for receipt in (folder, zipped):
            for line in (receipt / "SHA256SUMS").read_text().splitlines():
                sha, name = line.split("  ")
                self.assertEqual(sha, digest(receipt / name))
            self.assertIn("Numerical comparisons", (receipt / "report.md").read_text())
        marker = read_json(zipped.parent.parent / "latest.json")
        self.assertEqual(zipped.parent.parent / marker["report"], zipped / "report.md")
        self.assertEqual(self.audit()[1], zipped)

    def test_replay_cannot_resign_a_changed_delivery(self):
        _, folder = self.audit()
        before = digest(folder / "SHA256SUMS")
        (folder / "summary.tsv").write_text("unexpected edit")
        with self.assertRaisesRegex(ValueError, "Existing audit differs"):
            self.audit()
        self.assertEqual((folder / "summary.tsv").read_text(), "unexpected edit")
        self.assertEqual(digest(folder / "SHA256SUMS"), before)
        self.assertEqual(read_json(folder.parent.parent / "latest.json")["status"], "FAIL")
        self.assertFalse(list(folder.parent.glob(".pending-*")))

    def test_missing_artifact_path_does_not_downgrade_to_table_only(self):
        self.cfg["kinds"]["measurement"].update(artifact_path="file", artifact_hash="sha")
        audit, _ = self.audit()
        self.rejects(audit, "missing_artifact", "readings.csv", "file")

    def test_reject_empty_ledger_scope(self):
        self.cfg["validations"][0]["where"] = {"unit": "nonexistent"}
        self.cfg["tables"]["review"]["where"] = {"unit": "nonexistent"}
        audit, _ = self.audit()
        self.rejects(audit, "input_or_contract_error", "test-input.zip")

    def test_reject_unknown_metric(self):
        self.cfg["validations"][0]["metrics"] = ["unknown"]
        audit, _ = self.audit()
        self.rejects(audit, "input_or_contract_error", "test-input.zip")

    def test_alias_cannot_hide_disagreeing_column(self):
        data = rows(self.files["readings.csv"], ",")
        for row in data:
            row["candidate"] = "conflicting"
        self.files["readings.csv"] = encoded(data, ",")
        audit, _ = self.audit()
        self.rejects(audit, "table_format", "readings.csv")

    def test_blank_or_nonfinite_readings_are_excluded(self):
        for value in ("", "NaN", "inf"):
            with self.subTest(value=value):
                a = self.change("readings.csv", lambda rs: rs[0].update(mm=value))
                self.rejects(a, "invalid_number", "readings.csv", "deviation")
                self.rejects(a, "incomplete_group", "published.csv", "measured_mm")

    def test_stale_manifest_and_archive_pin(self):
        original = self.as_zip(self.files)
        self.cfg["expected_zip_sha256"] = digest(original)
        self.files["review.csv"] += b"\n"
        audit, _ = deliver(self.config(self.cfg), self.as_zip(self.files, False), self.out)
        self.rejects(audit, "checksum", "review.csv")
        self.rejects(audit, "input_revision", original.name)
        rebuilt, _ = self.audit()
        self.rejects(rebuilt, "input_revision", original.name)
        self.assertNotIn("checksum", [i["code"] for i in rebuilt["issues"]])

    def test_manifest_membership(self):
        self.files["unexpected.csv"] = b"hidden\n"
        audit, _ = deliver(self.config(self.cfg), self.as_zip(self.files, False), self.out)
        self.rejects(audit, "unlisted_member", "SHA256SUMS")

    def test_path_escape_is_rejected(self):
        self.cfg["tables"]["forecasts"]["file"] = "../foreign.csv"
        a, _ = self.audit()
        i = self.rejects(a, "input_or_contract_error", "test-input.zip")
        self.assertIn("Invalid relative input path", i["actual"])

    def test_duplicate_json_fields(self):
        self.cfg["tables"]["extra"] = {"file": "extra.json", "format": "json"}
        self.files["extra.json"] = b'{"value":"ok","value":"other"}'
        audit, _ = self.audit()
        self.rejects(audit, "table_format", "extra.json")

    def test_both_cli_modes_and_incompatible_flags(self):
        cfg = str(GAUGE / "task-v2.json")
        root = str(GAUGE / "data")
        shared = ["-o", str(self.out)]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["verify", "-c", cfg, "--input", root, *shared]), 0)
            self.assertEqual(
                main(
                    ["collect", "--verification-config", cfg, "--verification-input", root, *shared]
                ),
                0,
            )
        for extra in (
            ["--verification-input", root],
            ["--strict-evidence"],
            ["--verification-config", cfg, "--results", root],
        ):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
                main(["collect", *shared, *extra])
            self.assertEqual(ctx.exception.code, 2)


class PairedTests(Fixture):
    source = EXAMPLES / "paired"

    def setUp(self):
        super().setUp()
        self.cfg = self.source / "task.json"
        self.data = self.source / "data"
        self.files = {p.name: p.read_bytes() for p in self.data.iterdir()}

    def test_per_model_columns_and_different_keys(self):
        a, folder = deliver(self.cfg, self.data, self.out)
        self.assertEqual(a["status"], "PASS_WITH_LIMITS")
        self.assertEqual(a["model_invocations"], 0)
        self.assertEqual(a["counts"]["by_kind"], {"alpha": 16, "beta": 16})
        stats = rows((folder / "summary.tsv").read_bytes())
        for name in ("summary.tsv", "comparisons.tsv"):
            self.assertEqual(
                (folder / name).read_bytes(), (self.source / "expected" / name).read_bytes()
            )
        self.assertEqual(len(stats), 8)
        self.assertEqual(
            stats[0],
            {
                "target": "bench-A",
                "candidate": "cell-1",
                "stored.alpha_ms": "11",
                "stored.beta_ms": "15.5",
            },
        )
        self.assertEqual(stats[4]["stored.beta_ms"], "23.5")
        issues = rows((folder / "issues.tsv").read_bytes())
        self.assertEqual([r["code"] for r in issues], ["evidence_unavailable"])

    def test_strict_mode_rejects_missing_support(self):
        a, first = deliver(self.cfg, self.data, self.out)
        strict, second = deliver(self.cfg, self.data, self.out, strict=True)
        self.assertNotEqual(first, second)
        self.assertEqual(a["warnings"], 1)
        self.rejects(strict, "evidence_unavailable", "calibration.txt")
        self.assertEqual(strict["warnings"], 0)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(
                main(
                    [
                        "verify",
                        "--strict-evidence",
                        "-c",
                        str(self.cfg),
                        "--input",
                        str(self.data),
                        "-o",
                        str(self.out),
                    ]
                ),
                2,
            )

    def test_duplicate_does_not_replace_missing_observation(self):
        bad = rows(self.files["alpha.tsv"])
        bad[0] = bad[1].copy()
        self.files["alpha.tsv"] = encoded(bad)
        audit, folder = deliver(self.cfg, self.as_zip(self.files), self.out)
        self.rejects(audit, "duplicate_observation", "alpha.tsv")
        self.rejects(audit, "missing_key", "alpha.tsv")
        self.rejects(audit, "incomplete_group", "stored.tsv", "alpha_ms")
        summary = rows((folder / "summary.tsv").read_bytes())
        self.assertEqual(summary[0]["stored.alpha_ms"], "")
        self.assertEqual(summary[0]["stored.beta_ms"], "15.5")
        self.assertEqual(audit["counts"]["observation_rows"], 32)
        self.assertEqual(audit["counts"]["unique_observations"], 31)

    def test_foreign_zero_based_index(self):
        bad = rows(self.files["beta.tsv"])
        bad[0]["position"] = "0"
        self.files["beta.tsv"] = encoded(bad)
        audit, _ = deliver(self.cfg, self.as_zip(self.files), self.out)
        self.rejects(audit, "unexpected_key", "beta.tsv")
        self.rejects(audit, "missing_key", "beta.tsv")


if __name__ == "__main__":
    unittest.main()
