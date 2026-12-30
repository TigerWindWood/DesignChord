"""Offline checks for the four-mode archive format, using artificial metric rows."""

import csv
import sys
import tempfile
import unittest
from importlib import import_module
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from designchord.__main__ import main
from designchord.benchmark_final_evaluation import verify_final_scores as verifier
from designchord.io import read_json, table

scorer = import_module("designchord.benchmark_final_evaluation.005_final_score")


def example(mode):
    rows, components, core = [], {}, {}
    # A duplicate from another model, a second distinct record, and a separate cohort.
    for task, model, sequence, condition, utility in [
        ("a", "M1", "same", "one", 0.3),
        ("b", "M2", "same", "one", 0.5),
        ("c", "M3", "other", "one", 0.2),
        ("d", "M1", "same", "two", 0.3),
    ]:
        groups = dict(sequence=utility, feasibility=0.4)
        if mode == "partial_backbone":
            groups.update(af3_free=0.9, native_free=0.4, self_consistency=0.3)
        else:
            groups.update(structure=0.8, motif=0.6)
        components[task] = {k + ".x": (v, 1 / len(groups)) for k, v in groups.items()}
        core[task] = {"core_geometry_score": 100.0}
        rows.append(
            dict(
                task_id=task,
                sample_id="unit",
                condition=condition,
                Protein=task,
                Model=model,
                Sequence=sequence,
                Score=100 * sum(groups.values()) / len(groups),
                Rank=9,
                caTM_fixed=1,
                caRMSD=0,
                ca_lDDT=1,
                ca_pLDDT=80,
            )
        )
    return scorer.score_rows(mode, rows, components, core)


class FinalEvaluationTests(unittest.TestCase):
    def test_scores_and_cohort_specific_ranks(self):
        expected = {
            "fixed_backbone": 72,
            "sequence_conditioned": 60,
            "sidechain_conditioned": 60,
            "partial_backbone": 74.6,
        }
        self.assertEqual(scorer.WEIGHTS, verifier.WEIGHTS)
        self.assertEqual(set(scorer.MODES), set(expected))
        for mode, score in expected.items():
            with self.subTest(mode=mode):
                full, display = example(mode)
                self.assertEqual([r["Rank"] for r in full], [1, 2, 3, 1])
                self.assertEqual([r["Rank"] for r in display], [1, 2, 1])
                self.assertEqual([r["task_id"] for r in display], ["b", "c", "d"])
                self.assertEqual(display[0]["Model"], "M2;M1")
                self.assertEqual(display[0]["Old_Rank"], 9)
                self.assertAlmostEqual(display[0]["Score"], score)
                verifier.check_rows(display, mode)
                display[0]["New_sequence_contribution"] += 1
                with self.assertRaisesRegex(RuntimeError, "weight mismatch"):
                    verifier.check_rows(display, mode)

    def test_inconsistent_archived_score_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            table(
                root / "candidate_score_components.tsv",
                "task_id component utility effective_weight",
                [dict(task_id="a", component="sequence.x", utility=0.5, effective_weight=1)],
            )
            with self.assertRaisesRegex(RuntimeError, "does not reproduce old Score"):
                scorer.group_components(
                    root / "candidate_metrics_full.tsv",
                    [dict(task_id="a", Protein="a", Score=99)],
                )

    def test_cli_forwards_arguments_and_exit_status(self):
        for action, filename, arguments in (
            ("score", "005_final_score.py", ["--check", "--root", "archive one"]),
            ("submit", "run_final_evaluation.py", ["--prepare-only", "--workers", "2"]),
            ("verify", "verify_final_scores.py", ["--workbook", "example.xlsx"]),
        ):
            with (
                self.subTest(action=action),
                patch("designchord.benchmark_final_evaluation.find_spec"),
                patch("subprocess.run") as launch,
            ):
                launch.return_value.returncode = 2
                self.assertEqual(main(["final", action, *arguments]), 2)
                launch.assert_called_once()
                argv = launch.call_args.args[0]
                self.assertEqual(argv[0], sys.executable)
                self.assertEqual(Path(argv[2]), Path(scorer.__file__).with_name(filename))
                self.assertTrue(Path(argv[2]).is_file())
                defaults = ["--output", "final_evaluation"] if action == "score" else []
                self.assertEqual(argv[3:], defaults + arguments)

    @unittest.skipUnless(find_spec("pandas") and find_spec("openpyxl"), "Needs evaluation extra")
    def test_workbook_and_archive_verification(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            scored = {m: example(m) for m in scorer.MODES}
            selected = {m: (root / m, []) for m in scorer.MODES}
            scorer.write_outputs(root, selected, scored, "sequence.json", "partial.json")
            audit = read_json(root / "reweight_audit.json")
            for mode in scorer.MODES:
                with (root / f"{mode}.tsv").open(newline="", encoding="utf-8") as f:
                    self.assertEqual(len(list(csv.DictReader(f, delimiter="\t"))), 3)
                self.assertEqual(sum(r["n"] for r in audit["model_summary"][mode]), 4)
            self.assertEqual(main(["final", "verify", "--dir", folder]), 0)
            book = root / "comparison_all_reweighted.xlsx"
            self.assertEqual(main(["final", "verify", "--workbook", str(book)]), 0)
