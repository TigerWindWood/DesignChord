"""Reproduce aggregate reference statistics from fixed experimental archives."""

import argparse
import csv
import hashlib
import io
import math
import statistics
from collections import defaultdict
from pathlib import Path

from designchord.checks.assessment import BINARY, summarize
from designchord.io import check, save, table
from scripts.validate_release import COHORTS
from scripts.verify_biophysics import EXPRESSION, EXPRESSION_SHA, pinned


def rows(path, checksum):
    text = pinned(path, checksum).decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text), delimiter="\t"))


def expression_metrics():
    """Recalculate binary metrics for each row of Hon et al. (2021), Table 1."""
    result = []
    for r in rows(EXPRESSION, EXPRESSION_SHA):
        tp, tn, fp, fn = (int(r[k]) for k in ("tp", "tn", "fp", "fn"))
        check(tp + fn == tn + fp == 1550, "Unexpected class counts")
        n = tp + tn + fp + fn
        accuracy = (tp + tn) / n
        check(abs(100 * accuracy - float(r["accuracy_percent"])) <= 0.05, "Accuracy mismatch")
        norm = math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
        result.append(
            dict(
                row=r["row"],
                n=n,
                accuracy=accuracy,
                sensitivity=tp / (tp + fn),
                specificity=tn / (tn + fp),
                mcc=(tp * tn - fp * fn) / norm if norm else None,
            )
        )
    return result


def reference(records, binary):
    """Calculate a constant control for each excluded group."""
    estimates = {}
    for group in {k[2] for k in records}:
        train = [observation for k, observation in records.items() if k[2] != group]
        check(train, "At least two groups are necessary")
        values = [x for x, _ in train]
        if binary:
            center = statistics.mean(values)
        else:
            center = statistics.median(values)
            # For an even sample, both central order statistics must be known.
            upper = sorted(values)[len(values) // 2]
            check(all(x > upper for x, bounded in train if bounded), "Unidentified median")
        estimates.update({k: center for k in records if k[2] == group})
    return estimates


def controls(root):
    """Use published anonymous identifiers exclusively for grouping and matching."""
    observations, forecasts = {}, {}
    for name, (jobs_sha, values_sha, _, _) in COHORTS.items():
        base = root / name / "input"
        ids = [r["job"] for r in rows(base / "jobs.tsv", jobs_sha)]
        order = sorted(
            ids, key=lambda i: hashlib.sha256(("masked-antibodies-v1/" + i).encode()).digest()
        )
        folds = {k: str(i % 5) for i, k in enumerate(order)}
        grouped = defaultdict(dict)
        for r in rows(base / "biophysics.tsv", values_sha):
            item, label, value = r["job"], r["property"], r["value"]
            check(r["evidence"] == "measured" and item in folds, "Unexpected source record")
            if label in BINARY:
                group = r["context"].split(" · ")[0]
                record = (int(value == "TRUE"), False)
            else:
                group = folds[item]
                record = (float(value.lstrip(">")), value.startswith(">"))
            grouped[label][item, label, group] = record
        for endpoint, records in grouped.items():
            observations.update(records)
            values = reference(records, endpoint in BINARY)
            forecasts.update({k: (None, v) for k, v in values.items()})
    scored = summarize(forecasts, observations)
    # The first series is intentionally absent. These controls contain no model predictions.
    return {
        endpoint: dict(metric=r["metric"], censored=r["censored"], **r["methods"]["b"]["available"])
        for endpoint, r in scored.items()
    }


def cross_check(expression):
    """Verify published contingency tables with independent statistical libraries."""
    from scipy.stats import chi2_contingency
    from sklearn.metrics import accuracy_score, matthews_corrcoef

    for r, result in zip(rows(EXPRESSION, EXPRESSION_SHA), expression, strict=True):
        tp, tn, fp, fn = weights = [int(r[k]) for k in ("tp", "tn", "fp", "fn")]
        labels = [1, 0, 0, 1]
        calls = [1, 0, 1, 0]
        acc = accuracy_score(labels, calls, sample_weight=weights)
        mcc = matthews_corrcoef(labels, calls, sample_weight=weights)
        chi2 = chi2_contingency([[tp, fn], [fp, tn]], correction=False).statistic
        check(math.isclose(acc, result["accuracy"]), "Accuracy disagreement")
        check(math.isclose(mcc, result["mcc"]), "MCC disagreement")
        check(math.isclose(chi2, result["n"] * result["mcc"] ** 2), "Chi-square disagreement")
    return len(expression)


def run(out, cohorts=None, verify=False):
    expression = expression_metrics()
    results = {"scope": "External controls only", "expression_shared_n": 3100}
    if verify:
        results["verified_matrices"] = cross_check(expression)
    if cohorts is not None:
        results["reference"] = controls(cohorts)
    out.mkdir(parents=True, exist_ok=False)
    table(out / "expression.tsv", "row n accuracy sensitivity specificity mcc", expression)
    save(out / "controls.json", results)
    print(f"External references only | {len(expression)} rows on one shared test set")
    print(out / "expression.tsv")
    if cohorts is not None:
        print(out / "controls.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cohorts", type=Path, help="Output of scripts.verify_biophysics")
    parser.add_argument("-o", "--out", type=Path, required=True, help="New result directory")
    parser.add_argument(
        "--cross-check",
        action="store_true",
        help="Verify binary counts using SciPy and scikit-learn",
    )
    args = parser.parse_args()
    run(args.out, args.cohorts, args.cross_check)
