"""Synthetic unit tests for the arithmetic and the evaluation contract."""

import itertools
import unittest

import numpy as np

from designchord.checks import paired_ranks as paired


class PairedTests(unittest.TestCase):
    def test_exact_p_and_ties(self):
        k = paired.panel(
            {"up": [1, 2, 3, 4], "down": [4, 3, 2, 1], "ties": [1, 1, 2, 3]},
            {"outcome": [1, 2, 3, 4]},
        )
        v = k["endpoints"]["outcome"]["association"]
        self.assertAlmostEqual(v["up"]["rho"], 1)
        self.assertAlmostEqual(v["down"]["rho"], -1)
        self.assertAlmostEqual(v["up"]["p_exact"], 2 / 24)
        self.assertAlmostEqual(v["ties"]["rho"], np.sqrt(0.9))
        self.assertAlmostEqual(v["ties"]["concordance"]["fraction"], 5.5 / 6)
        self.assertEqual(k["permutations"], 24)

    def test_replicates(self):
        w, mass = paired.weights(4)
        self.assertEqual(int(mass.sum()), 256)
        a = np.array([1.0, 1.0, 5.0, 3.0])
        b = np.array([2.0, 1.0, 4.0, 5.0])
        weighted = np.sum(paired.rank_vectors(a, w) * paired.rank_vectors(b, w), axis=1)

        def ranks(t):
            return [1 + sum(z < v for z in t) + (sum(z == v for z in t) - 1) / 2 for v in t]

        raw = []
        for ix in itertools.product(range(4), repeat=4):
            x, y = ranks(a[list(ix)]), ranks(b[list(ix)])
            if len(set(x)) > 1 and len(set(y)) > 1:
                raw.append(np.corrcoef(x, y)[0, 1])
        valid = np.isfinite(weighted)
        values = np.repeat(weighted[valid], mass[valid])
        np.testing.assert_allclose(sorted(values), sorted(raw), atol=1e-12)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            paired.panel({"x": [1, 1, 1]}, {"y": [1, 2, 3]})
        with self.assertRaises(ValueError):
            paired.panel({"x": [1, 2, 3]}, {"y": [1, 2, np.nan]})

    def test_family_correction(self):
        stats = paired.panel({"a": [1, 2, 3, 4], "b": [1, 3, 2, 4]}, {"x": [1, 2, 3, 4]})
        paired.holm(stats)
        rows = stats["endpoints"]["x"]["association"]
        self.assertAlmostEqual(rows["a"]["p_holm"], 4 / 24)
        self.assertGreaterEqual(rows["b"]["p_holm"], rows["b"]["p_exact"])
        contrast = stats["endpoints"]["x"]["contrasts"]["a"]["b"]
        self.assertAlmostEqual(contrast["delta"], 0.2)
        self.assertEqual(contrast["total_draws"], 256)
        self.assertEqual(contrast["retained_draws"], 252)

    def test_incomplete_panel(self):
        for x in ({}, {"a": [1, 2, 3, 4]}, {"a": [1, 2]}, {"a": list(range(9))}):
            with self.assertRaises(ValueError):
                paired.panel(x, {"b": [1, 2, 3]})
