"""Score archived measurements and fixed calls using the original study endpoints.

This statistical module consumes anonymous tables and produces aggregate estimates.
It has no dependencies on models, structures, sequence inputs or the design workflow.
"""

import argparse
import csv
import hashlib
import io
import math
import statistics as stats
from collections import Counter, defaultdict
from itertools import groupby
from pathlib import Path

from designchord.io import check, digest, fingerprint, read_json, save, slug, table

SOL, EXP, AGG, TM, STO = (
    "solubility",
    "soluble_expression",
    "aggregation",
    "thermal_stability",
    "oligomeric_state",
)
KEY = ("id", "endpoint", "group")
CALLS = (*KEY, "method", "value", "category")
TRUTH = (*KEY, "value", "category")
LEVELS = ("Low", "Medium", "High")
PLOT_PROXY = {"Soluble": 30.0, "Precipitated": 0.0}
COLUMNS = "scope endpoint method population subset group n metric estimate"


def _cell(endpoint, value, category, observed):
    """Interpret an entire cell pair. Only a completely empty forecast is missing."""
    if not observed and not value and not category:
        return None
    if endpoint == STO:
        codes = value.split("|")
        check(not category and len(codes) <= (1 if observed else 3), "Invalid composition count")
        check(len(set(codes)) == len(codes), "Repeated composition")
        return tuple(slug(code, "composition code") for code in codes)
    if endpoint == AGG and observed:
        check(not value and category in ("Low", "High"), "Expected a binary risk category")
        return None, category
    if endpoint == EXP:
        check(category in LEVELS, "Expected an expression level")
    elif endpoint == AGG:
        check(category in ("Low", "Moderate", "High"), "Expected an aggregation risk category")
    else:
        check(not category, "Unexpected category")
    if endpoint == SOL and observed and value in PLOT_PROXY:
        return value, ""
    number = float(value)
    check(math.isfinite(number), "Nonfinite number")
    if endpoint == SOL and observed:
        check(0 <= number <= 100, "Invalid precipitation midpoint")
    if endpoint == EXP:
        check(number >= 0, "Negative yield")
    return number, category


def _read(raw, observed=False):
    rows = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), delimiter="\t", strict=True)
    header = TRUTH if observed else CALLS
    check(tuple(next(rows, ())) == header, f"Expected columns {header}")
    data = {}
    for i, row in enumerate(rows, 2):
        check(len(row) == len(header), f"Invalid field count in row {i}")
        item, endpoint, group = row[:3]
        check(endpoint in (SOL, EXP, AGG, TM, STO), f"Unexpected endpoint in row {i}")
        key = (slug(item, "anonymous ID"), endpoint, slug(group, "group"))
        if not observed:
            key += (slug(row[3], "method"),)
        check(key not in data, f"Duplicate key in row {i}")
        data[key] = _cell(endpoint, row[-2], row[-1], observed)
    check(data, "Empty table")
    return data


def _ranks(values):
    positions = defaultdict(list)
    for rank, i in enumerate(sorted(range(len(values)), key=values.__getitem__), 1):
        positions[values[i]].append(rank)
    ranks = {v: stats.mean(pos) for v, pos in positions.items()}
    return [ranks[v] for v in values]


def _correlation(x, y):
    if len(x) < 3 or len(set(x)) < 2 or len(set(y)) < 2:
        return None
    return stats.correlation(x, y)


def _association(x, y):
    return {"pearson_r": _correlation(x, y), "spearman_rho": _correlation(_ranks(x), _ranks(y))}


def _errors(pairs):
    x = [p[0] for p, _ in pairs]
    y = [t[0] for _, t in pairs]
    errors = [abs(a - b) for a, b in zip(x, y)]
    return {
        "mae": stats.mean(errors) if errors else None,
        "rmse": math.hypot(*errors) / math.sqrt(len(errors)) if errors else None,
        **_association(x, y),
    }


def _ratio(num, den):
    return num / den if den else None


def _discrimination(pairs):
    """Compute AUROC with tied ranks and average precision at distinct score thresholds."""
    scores = [p[0] for p, _ in pairs]
    positive = [t[1] == "High" for _, t in pairs]
    n = sum(positive)
    if not 0 < n < len(scores):
        return {"auroc": None, "average_precision": None}
    rank_sum = sum(r for r, pos in zip(_ranks(scores), positive) if pos)
    auc = (rank_sum - n * (n + 1) / 2) / (n * (len(scores) - n))
    hits = total = 0
    ap = 0.0
    order = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
    for _, indices in groupby(order, key=scores.__getitem__):
        block = [positive[i] for i in indices]
        hits += sum(block)
        total += len(block)
        ap += sum(block) / n * hits / total
    return {"auroc": auc, "average_precision": ap}


def _risk(pairs, categories):
    counts = Counter((p[1] in categories, t[1] == "High") for p, t in pairs)
    tp, tn = counts[True, True], counts[False, False]
    fp, fn = counts[True, False], counts[False, True]
    return dict(
        accuracy=_ratio(tp + tn, len(pairs)),
        sensitivity=_ratio(tp, tp + fn),
        specificity=_ratio(tn, tn + fp),
        f1=_ratio(2 * tp, 2 * tp + fp + fn),
        mcc=_ratio(tp * tn - fp * fn, math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))),
    )


def _solubility(groups, emit):
    for subset in ("measured", "plot_proxy_30_0"):
        summaries = defaultdict(list)
        for group, pairs in sorted(groups.items()):
            xy = [
                (p[0], PLOT_PROXY.get(t[0], t[0]))
                for p, t in pairs
                if subset != "measured" or t[0] not in PLOT_PROXY
            ]
            fields = _association([x for x, _ in xy], [y for _, y in xy])
            emit(subset, len(xy), fields, group)
            for k, v in fields.items():
                if v is not None:
                    summaries[k].append(v)
        for metric in ("pearson_r", "spearman_rho"):
            values = summaries[metric]
            emit(
                subset,
                len(values),
                {"median_group_" + metric: stats.median(values) if values else None},
            )


def _score(endpoint, rows, emit):
    if endpoint == SOL:
        _solubility(rows, emit)
        return
    pairs = [pair for group in rows.values() for pair in group]
    n = len(pairs)
    if endpoint == EXP:
        correct = [(p, t) for p, t in pairs if p[1] == t[1]]
        ovr = sum((p[1] == c) == (t[1] == c) for p, t in pairs for c in LEVELS)
        emit(
            "all",
            n,
            dict(
                exact_accuracy=_ratio(len(correct), n),
                macro_ovr_accuracy=_ratio(ovr, n * len(LEVELS)),
                **_errors(pairs),
            ),
        )
        emit("correct_class_only", len(correct), _errors(correct))
    elif endpoint == TM:
        hits = sum(abs(p[0] - t[0]) <= 7 for p, t in pairs)
        emit("all", n, dict(within_7_C=_ratio(hits, n), **_errors(pairs)))
    elif endpoint == AGG:
        emit("continuous_score", n, _discrimination(pairs))
        emit("moderate_or_high", n, _risk(pairs, {"High", "Moderate"}))
        emit("high_only", n, _risk(pairs, {"High"}))
    else:

        def composition(items, group=""):
            size = len(items)
            top1 = sum(p is not None and p[0] == t[0] for p, t in items)
            top3 = sum(p is not None and t[0] in p for p, t in items)
            emit(
                "exact_composition",
                size,
                dict(top1_accuracy=_ratio(top1, size), up_to_3_accuracy=_ratio(top3, size)),
                group,
            )

        composition(pairs)
        if len(rows) > 1:
            for group, items in sorted(rows.items()):
                composition(items, group)


def _registry(calls):
    registry = defaultdict(dict)
    for (item, endpoint, group, method), value in calls.items():
        registry[endpoint].setdefault((item, group), {})[method] = value
    for entries in registry.values():
        methods = {method for row in entries.values() for method in row}
        check(
            all(len(row) == len(methods) for row in entries.values()),
            "Register missing forecasts explicitly for every method",
        )
    return registry


def score(predictions, outcomes):
    return _summarize(_registry(_read(predictions)), _read(outcomes, observed=True))


def _summarize(registry, observed):
    """Use complete method registries so absent predictions cannot silently drop targets."""
    keys = {(i, e, g) for e, entries in registry.items() for i, g in entries}
    check(keys == observed.keys(), "Mismatch between registered and observed keys")
    metrics, coverage = [], []
    for endpoint, entries in sorted(registry.items()):
        methods = sorted({method for row in entries.values() for method in row})
        common = {k for k, v in entries.items() if None not in v.values()}
        for method in methods:
            available = {k for k, v in entries.items() if v[method] is not None}
            coverage.append(
                dict(
                    endpoint=endpoint,
                    method=method,
                    registered=len(entries),
                    available=len(available),
                    common=len(common),
                )
            )
            populations = {"available": available}
            if endpoint == STO:
                populations["all_targets"] = set(entries)
            if len(methods) > 1:
                populations["common"] = common
            for population, selected in populations.items():
                groups = defaultdict(list)
                for item, group in sorted(selected):
                    groups[group].append(
                        (entries[item, group][method], observed[item, endpoint, group])
                    )

                def emit(subset, n, fields, group=""):
                    for metric, estimate in fields.items():
                        check(estimate is None or math.isfinite(estimate), "Nonfinite metric")
                        metrics.append(
                            dict(
                                scope="RETROSPECTIVE",
                                endpoint=endpoint,
                                method=method,
                                population=population,
                                subset=subset,
                                group=group,
                                n=n,
                                metric=metric,
                                estimate="NA" if estimate is None else estimate,
                            )
                        )

                _score(endpoint, groups, emit)
    return coverage, metrics


def assess(out, predictions, outcome_sha256, outcomes=None, anchor=None):
    """Commit to the forecasts, scoring implementation and expected outcome digest."""
    check(
        len(outcome_sha256) == 64 and all(c in "0123456789abcdef" for c in outcome_sha256),
        "Expected a lowercase SHA-256 outcome digest",
    )
    check((outcomes is None) == (anchor is None), "Use --outcomes and --anchor together")
    raw = predictions.read_bytes()
    calls = _read(raw)
    registry = _registry(calls)
    manifest = dict(
        schema=1,
        rows=len(calls),
        forecast_sha256=hashlib.sha256(raw).hexdigest(),
        outcome_sha256=outcome_sha256,
        scorer_sha256=digest(Path(__file__)),
    )
    seal = fingerprint(manifest)
    if outcomes is None:
        out.mkdir(parents=True, exist_ok=False)
        save(out / "lock.json", manifest)
        return seal
    check(anchor == seal and read_json(out / "lock.json") == manifest, "Registration mismatch")
    dest = out / "results"
    check(not dest.exists(), "Results already exist")
    truth = outcomes.read_bytes()
    check(hashlib.sha256(truth).hexdigest() == outcome_sha256, "Outcome digest mismatch")
    coverage, metrics = _summarize(registry, _read(truth, observed=True))
    dest.mkdir(exist_ok=False)
    table(dest / "coverage.tsv", "endpoint method registered available common", coverage)
    table(dest / "metrics.tsv", COLUMNS, metrics)
    save(
        dest / "assessment.json",
        dict(
            scope="RETROSPECTIVE",
            model_invocations=0,
            fingerprint=seal,
            forecast_rows=len(calls),
            metric_rows=len(metrics),
        ),
    )
    return seal


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--outcome-sha256", required=True)
    parser.add_argument("--outcomes", type=Path)
    parser.add_argument("--anchor")
    parser.add_argument("-o", "--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        seal = assess(**vars(args))
    except (OSError, ValueError, ArithmeticError, csv.Error) as exc:
        parser.error(str(exc))
    print(seal)


if __name__ == "__main__":
    main()
