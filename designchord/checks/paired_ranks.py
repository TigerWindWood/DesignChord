"""Exact rank statistics for small, paired panels of anonymous measurements."""

import itertools
import math

import numpy as np

from designchord.io import check as require


def weights(n):
    """Compress all n**n paired bootstrap draws by multinomial multiplicity."""
    require(3 <= n <= 8, "Unrecognized panel size")
    counts, mass = [], []
    for ix in itertools.combinations_with_replacement(range(n), n):
        row = [ix.count(j) for j in range(n)]
        counts.append(row)
        mass.append(math.factorial(n) // math.prod(math.factorial(k) for k in row))
    require(sum(mass) == n**n, "Incorrect resampling mass")
    return np.array(counts, dtype=float), np.array(mass, dtype=np.int64)


def rank_vectors(values, w):
    """Return centered weighted midranks, scaled to unit Euclidean length."""
    x = np.asarray(values, dtype=float)
    require(
        x.ndim == 1 and x.size == w.shape[1] and np.isfinite(x).all(),
        "Invalid observations",
    )
    doubled_rank = (x[None, :] > x[:, None]).astype(float) - (x[None, :] < x[:, None])
    z = (w @ doubled_rank) * np.sqrt(w)
    scale = np.linalg.norm(z, axis=1, keepdims=True)
    return np.divide(z, scale, out=np.full_like(z, np.nan), where=scale > 0)


def percentile(values, mass, q):
    order = np.argsort(values)
    idx = np.searchsorted(np.cumsum(mass[order]), q * int(mass.sum()), side="left")
    return float(values[order[idx]])


def concordance(x, y):
    sign = [
        (1 if x[i] > x[j] else -1 if x[i] < x[j] else 0) * (1 if y[i] > y[j] else -1)
        for i, j in itertools.combinations(range(len(x)), 2)
        if y[i] != y[j]
    ]
    return dict(
        pairs=len(sign),
        matched=sign.count(1),
        ties=sign.count(0),
        fraction=(sign.count(1) + 0.5 * sign.count(0)) / len(sign) if sign else None,
    )


def contrast(diff, mass, n):
    boots = diff[n + 1 :]
    ok = np.isfinite(boots)
    require(ok.any(), "No defined paired replicates")
    loo = diff[1 : n + 1]
    good = loo[np.isfinite(loo)]
    return dict(
        delta=float(diff[0]),
        retained_draws=int(mass[ok].sum()),
        total_draws=int(mass.sum()),
        percentile_95=[percentile(boots[ok], mass[ok], q) for q in (0.025, 0.975)],
        leave_one_out_range=[float(good.min()), float(good.max())] if good.size else None,
        defined_omissions=int(good.size),
    )


def panel(x, y):
    """Compare numeric columns on the same ordered set of three to eight complete cases."""
    require(bool(x) and bool(y), "Both panels must have observations")
    x = {k: np.asarray(v, dtype=float) for k, v in x.items()}
    y = {k: np.asarray(v, dtype=float) for k, v in y.items()}
    n = next(iter(x.values())).size
    freq, mass = weights(n)
    w = np.vstack((np.ones((1, n)), 1 - np.eye(n), freq))
    perm = np.array(list(itertools.permutations(range(n))))
    scores = {k: rank_vectors(v, w) for k, v in x.items()}
    result = {}
    for label, v in y.items():
        ref = rank_vectors(v, w)
        require(np.isfinite(ref[0]).all(), "Constant endpoint")
        corrs, stats = {}, {}
        for name, z in scores.items():
            rho = np.sum(ref * z, axis=1)
            require(np.isfinite(rho[0]), "Constant ranking")
            corrs[name] = rho
            null = ref[0, perm] @ z[0]
            p = float(np.count_nonzero(np.abs(null) >= abs(rho[0]) - 1e-12) / len(null))
            stats[name] = dict(rho=float(rho[0]), p_exact=p, concordance=concordance(x[name], v))
        # Compute all ordered contrasts without selecting a preferred method.
        paired = {
            a: {b: contrast(corrs[a] - corrs[b], mass, n) for b in scores if b != a} for a in scores
        }
        result[label] = dict(association=stats, contrasts=paired)
    return dict(n=n, permutations=len(perm), endpoints=result)


def holm(primary):
    """Adjust a prespecified family of two-sided association tests in place."""
    rows = sorted(
        (r for e in primary["endpoints"].values() for r in e["association"].values()),
        key=lambda r: r["p_exact"],
    )
    previous = 0
    for i, row in enumerate(rows):
        previous = min(1.0, max(previous, (len(rows) - i) * row["p_exact"]))
        row["p_holm"] = previous
