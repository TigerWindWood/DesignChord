"""Numerical and registration tests for the optional published endpoint scorer."""

import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from designchord.checks.published import AGG, EXP, SOL, STO, TM, assess, main, score

P = "id\tendpoint\tgroup\tmethod\tvalue\tcategory\n"
Y = "id\tendpoint\tgroup\tvalue\tcategory\n"


def tables(endpoint, methods, observations, groups=None):
    groups = groups or ["G"] * len(observations)
    x, y = [], []
    for i, (v, g) in enumerate(zip(observations, groups)):
        key = f"i{i}\t{endpoint}\t{g}\t"
        y.append(key + v + "\n")
        for method, values in methods.items():
            x.append(key + method + "\t" + values[i] + "\n")
    return (P + "".join(x)).encode(), (Y + "".join(reversed(y))).encode()


def numbers(*values):
    return [str(v) + "\t" for v in values]


class PublishedTests(unittest.TestCase):
    def result(self, endpoint, methods, truth, groups=None):
        self.coverage, rows = score(*tables(endpoint, methods, truth, groups))
        self.assertTrue(all(r["scope"] == "RETROSPECTIVE" for r in rows))
        self.rows = {
            (r["method"], r["population"], r["subset"], r["metric"], r["group"]): (
                r["n"],
                r["estimate"],
            )
            for r in rows
        }
        self.assertEqual(len(self.rows), len(rows))

    def get(self, metric, subset="all", population="available", group="", method="M"):
        return self.rows[method, population, subset, metric, group]

    def test_qualitative_endpoints_only_affect_sensitivity(self):
        self.result(
            SOL, {"M": numbers(3, 2, 1, 30, 0)}, numbers(1, 2, 3, "Soluble", "Precipitated")
        )
        n, r = self.get("pearson_r", "measured", group="G")
        self.assertEqual(n, 3)
        self.assertAlmostEqual(r, -1)
        n, r = self.get("pearson_r", "plot_proxy_30_0", group="G")
        self.assertEqual(n, 5)
        self.assertGreater(r, 0.99)

    def test_group_median_excludes_constant_and_small_groups(self):
        self.result(
            SOL,
            {"M": numbers(1, 2, 3, 4, 1, 1, 1, 1, 2)},
            numbers(1, 2, 3, 4, 4, 5, 6, 3, 4),
            list("AAAABBBCC"),
        )
        self.assertEqual(self.get("pearson_r", "measured", group="B"), (3, "NA"))
        self.assertEqual(self.get("pearson_r", "measured", group="C"), (2, "NA"))
        n, r = self.get("median_group_pearson_r", "measured")
        self.assertEqual(n, 1)
        self.assertAlmostEqual(r, 1)

    def test_yield_conditional_and_overall_errors_differ(self):
        self.result(
            EXP,
            {"M": ["2\tMedium", "2\tMedium", "2\tMedium"]},
            ["2\tMedium", "2\tMedium", "11\tHigh"],
        )
        self.assertEqual(self.get("exact_accuracy"), (3, 2 / 3))
        self.assertEqual(self.get("macro_ovr_accuracy"), (3, 7 / 9))
        self.assertEqual(self.get("mae"), (3, 3))
        self.assertEqual(self.get("rmse", "correct_class_only"), (2, 0))
        self.assertEqual(self.get("pearson_r"), (3, "NA"))

    def test_risk_ties_and_moderate_label(self):
        self.result(AGG, {"M": ["2\tModerate", "2\tLow", "1\tLow"]}, ["\tHigh", "\tLow", "\tLow"])
        self.assertEqual(self.get("auroc", "continuous_score"), (3, 0.75))
        self.assertEqual(self.get("average_precision", "continuous_score"), (3, 0.5))
        self.assertEqual(self.get("accuracy", "moderate_or_high"), (3, 1))
        self.assertEqual(self.get("accuracy", "high_only"), (3, 2 / 3))
        self.assertEqual(self.get("mcc", "high_only"), (3, "NA"))

    def test_degenerate_risk_is_not_a_perfect_auroc(self):
        self.result(AGG, {"M": ["2\tHigh"]}, ["\tHigh"])
        self.assertEqual(self.get("auroc", "continuous_score"), (1, "NA"))

    def test_continuous_tm_and_seven_degree_limit(self):
        self.result(TM, {"M": numbers(50, 50, 65)}, numbers(43, 50, 73))
        self.assertEqual(self.get("within_7_C"), (3, 2 / 3))
        self.assertAlmostEqual(self.get("rmse")[1], (113 / 3) ** 0.5)
        self.assertAlmostEqual(self.get("spearman_rho")[1], 3**0.5 / 2)

    def test_coverage_and_exact_compositions(self):
        self.result(
            STO,
            {"M": numbers("A2", "A2|B1|A1B1", ""), "B": numbers("", "B1", "A1")},
            numbers("A2", "A1B1", "A1"),
            ["X", "Y", "X"],
        )
        self.assertEqual(self.get("top1_accuracy", "exact_composition"), (2, 0.5))
        self.assertEqual(self.get("top1_accuracy", "exact_composition", "all_targets"), (3, 1 / 3))
        self.assertEqual(
            self.get("up_to_3_accuracy", "exact_composition", "all_targets"), (3, 2 / 3)
        )
        self.assertEqual(self.get("top1_accuracy", "exact_composition", "common"), (1, 0))
        self.assertEqual(
            self.get("top1_accuracy", "exact_composition", "all_targets", "X"), (2, 0.5)
        )

    def test_no_pairing_does_not_imply_zero_error(self):
        self.result(TM, {"M": numbers(2, ""), "B": numbers("", 4)}, numbers(1, 3))
        self.assertEqual(self.get("mae", population="common"), (0, "NA"))
        self.assertEqual(self.get("mae"), (1, 1))

    def test_invalid_cells(self):
        for endpoint, p, y in [
            (SOL, "3\t", "101\t"),
            (STO, "a|a\t", "a\t"),
            (STO, "a|b|c|d\t", "d\t"),
            (TM, "55\t", ">55\t"),
            (TM, "inf\t", "1\t"),
            (AGG, "2\tMedium", "\tHigh"),
            (EXP, "-2\tLow", "4\tHigh"),
            (EXP, "3\t", "5\tLow"),
            (AGG, "2\tHigh", "3\tLow"),
        ]:
            with self.subTest(endpoint=endpoint, p=p), self.assertRaises(ValueError):
                score(*tables(endpoint, {"M": [p]}, [y]))

    def test_complete_registry_and_unique_keys(self):
        x, y = tables(TM, {"M": numbers(1, 2), "B": numbers(1, 2)}, numbers(1, 2))
        for a, b in [
            (x + x.splitlines(True)[1], y),
            (x, y + y.splitlines(True)[1]),
            (x, y.replace(b"i1", b"i8")),
            (x, y.replace(b"\tG", b"\tZ")),
            (b"".join(x.splitlines(True)[:-1]), y),
        ]:
            with self.assertRaises(ValueError):
                score(a, b)

    def test_two_stage_cli_and_mutations(self):
        x, y = tables(TM, {"M": numbers(1, 2)}, numbers(1, 2))
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            pred, obs, out = root / "p", root / "y", root / "run"
            pred.write_bytes(x)
            expected = hashlib.sha256(y).hexdigest()
            args = ["--predictions", str(pred), "--outcome-sha256", expected, "-o", str(out)]
            with contextlib.redirect_stdout(io.StringIO()) as buf:
                main(args)
            seal = buf.getvalue().strip()
            self.assertFalse(obs.exists())
            self.assertFalse((out / "results").exists())
            with self.assertRaisesRegex(ValueError, "Registration mismatch"):
                assess(out, pred, expected, obs, "invalid")
            pred.write_bytes(x + b"i2\tthermal_stability\tG\tM\t1\t\n")
            with self.assertRaisesRegex(ValueError, "Registration mismatch"):
                assess(out, pred, expected, obs, seal)
            pred.write_bytes(x)
            obs.write_bytes(y + b"\n")
            with self.assertRaisesRegex(ValueError, "Outcome digest"):
                assess(out, pred, expected, obs, seal)
            self.assertFalse((out / "results").exists())
            obs.write_bytes(y)
            with contextlib.redirect_stdout(io.StringIO()):
                main(args + ["--outcomes", str(obs), "--anchor", seal])
            report = json.loads((out / "results/assessment.json").read_bytes())
            self.assertEqual(report["model_invocations"], 0)
            self.assertEqual(report["scope"], "RETROSPECTIVE")
            with self.assertRaisesRegex(ValueError, "already exist"):
                assess(out, pred, expected, obs, seal)
