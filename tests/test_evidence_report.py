"""Regression checks for stand-alone evidence reports and the final collection stage."""

import contextlib
import csv
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from designchord.__main__ import main
from designchord.biophysics import COLUMNS, PROPERTIES
from designchord.evidence_report import archive
from designchord.io import digest, read_json, save, table


def read(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


class ArchivedEvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.inputs = self.root / "archive"
        self.dest = self.root / "report"
        self.registry = self.inputs / "mapping.tsv"
        self.data = self.inputs / "biophysics.tsv"
        table(
            self.registry,
            "candidate job",
            [dict(job="J1", candidate="a"), dict(job="J2", candidate="b")],
        )
        self.measurement = dict(
            job="J1",
            property="thermal_stability",
            evidence="measured",
            value="51.2",
            unit="°C",
            context="assay & conditions",
            source="synthetic-assay",
            replicate="1",
        )

    def test_cli_reports_scope_conditions_and_replicates_without_running_models(self):
        prediction = dict(
            self.measurement,
            evidence="predicted",
            value="0.80",
            unit="score",
            context="<domain>",
            source="synthetic-model",
        )
        pair = [self.measurement, dict(self.measurement, replicate="2")]
        table(self.data, COLUMNS, [prediction] + pair)
        before = {p: digest(p) for p in self.inputs.iterdir()}
        cmd = ["evidence", "--input", str(self.inputs), "-o", str(self.dest), "--synthetic"]
        with contextlib.redirect_stdout(io.StringIO()), patch("subprocess.run") as invoke:
            self.assertEqual(main(cmd), 0)
            invoke.assert_not_called()
        self.assertEqual({p: digest(p) for p in self.inputs.iterdir()}, before)
        stats = read_json(self.dest / "status.json")
        self.assertEqual(stats["registry_sha256"], before[self.registry])
        self.assertEqual(stats["biophysics"]["source_sha256"], before[self.data])
        self.assertEqual(stats["model_invocations"], 0)
        self.assertEqual(read(self.dest / "predictions.tsv"), [prediction])
        self.assertEqual(read(self.dest / "measurements.tsv"), pair)
        cells = read(self.dest / "biophysics_by_input.tsv")
        self.assertEqual(len(cells), 2 * len(PROPERTIES))
        self.assertEqual(
            [c for c in cells if c["status"] != "unreported"],
            [
                dict(
                    job="J1",
                    candidate="a",
                    property="thermal_stability",
                    predictions="1",
                    measurements="2",
                    status="both",
                )
            ],
        )
        html = (self.dest / "index.html").read_text()
        for part in (
            "Synthetic demonstration",
            "Reported model scope",
            "&lt;domain&gt;",
            "assay &amp; conditions",
            "0.80",
            "51.2",
            "°C",
            "unreported",
        ):
            self.assertIn(part, html)
        self.assertNotIn("<domain>", html)

    def test_missing_evidence_retains_denominator(self):
        stats = archive(self.registry, self.dest)
        self.assertIsNone(stats["biophysics"]["source_sha256"])
        self.assertEqual(stats["jobs"], 2)
        for prop in stats["biophysics"]["coverage"]:
            self.assertEqual(prop["unreported"], 2)
        self.assertEqual(read(self.dest / "predictions.tsv"), [])
        self.assertEqual(read(self.dest / "measurements.tsv"), [])

    def test_ambiguous_archive_requires_explicit_registry_and_preserves_demo_flag(self):
        table(self.inputs / "jobs.tsv", "job", [dict(job="J1")])
        save(self.inputs / "plan.json", {"demo": True})
        with self.assertRaisesRegex(ValueError, "single"):
            archive(self.inputs, self.dest)
        self.assertFalse(self.dest.exists())
        archive(self.inputs / "jobs.tsv", self.dest)
        self.assertTrue(read_json(self.dest / "status.json")["synthetic"])

    def test_explicit_source_overrides_adjacent_table(self):
        table(self.data, COLUMNS, [dict(self.measurement, job="outside")])
        file = self.root / "separate.tsv"
        table(file, COLUMNS, [self.measurement])
        with self.assertRaisesRegex(ValueError, "Unknown job"):
            archive(self.inputs, self.dest)
        self.assertFalse(self.dest.exists())
        archive(self.inputs, self.dest, file)
        self.assertEqual(read(self.dest / "measurements.tsv"), [self.measurement])

    def test_existing_outputs_and_registry_cannot_be_replaced(self):
        for target in (self.inputs, self.registry, self.root):
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, "new output"):
                archive(self.inputs, target)
        self.assertEqual(len(read(self.registry)), 2)

    def test_registry_collisions_and_malformed_identifiers(self):
        for text in (
            "job\tjob\nJ1\tJ2",
            "job\nJ1\nJ1",
            "job\tcandidate\nJ1\ta\nJ2\ta",
            "job\n=1+1",
            "job\nJ1\textra",
            'job\n"unfinished',
        ):
            self.registry.write_text(text)
            with self.subTest(text=text), self.assertRaises(ValueError):
                archive(self.inputs, self.dest)
            self.assertFalse(self.dest.exists())

    def test_run_and_collect_share_the_final_reporting_stage(self):
        from designchord.demo import demo
        from designchord.results import collect

        d = self.root / "demo"
        demo(d)
        run = d / "run"
        row = dict(self.measurement, job=read(run / "jobs.tsv")[0]["job"])
        table(self.data, COLUMNS, [row])
        # Reuse synthetic structures so only the reporting path is exercised.
        with (
            patch("designchord.plan.prepare", return_value=read_json(run / "plan.json")),
            patch("designchord.runner.worker"),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            code = main(["run", "-c", "unused", "-o", str(run), "--biophysics", str(self.data)])
        self.assertEqual(code, 0)
        report = run / "report"
        self.assertIn("biophysics.html", (report / "index.html").read_text())
        self.assertIn("51.2", (report / "biophysics.html").read_text())
        self.assertEqual(read(report / "measurements.tsv"), [row])
        collect(run)
        self.assertNotIn("51.2", (report / "biophysics.html").read_text())
        self.assertEqual(read(report / "measurements.tsv"), [])
