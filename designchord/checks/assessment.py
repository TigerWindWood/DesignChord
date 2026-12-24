"""Evaluate two archived, pseudonymous prediction series against independent observations."""

import csv
import hashlib
import io
import math
import statistics
from collections import defaultdict
from pathlib import Path

from designchord.io import check, digest, fingerprint, read_json, save, slug, table

BINARY = ("solubility", "soluble_expression", "oligomeric_state")
ENDPOINTS = (*BINARY, "thermal_stability", "aggregation")
KEY = ("id", "endpoint", "context")
FORECAST = (*KEY, "a", "b")
OBSERVATION = (*KEY, "value")


def numeric(value, binary, observed):
    if value == "":
        return None
    censored = observed and not binary and value.startswith(">")
    x = float(value[1:] if censored else value)
    check(math.isfinite(x), "Expected a finite number")
    if binary:
        check(x in (0, 1) if observed else 0 <= x <= 1, "Invalid binary label or probability")
    return (x, censored) if observed else x


def parse(raw, header):
    rows = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), delimiter="\t", strict=True)
    check(tuple(next(rows, [])) == header, f"Expected the columns {', '.join(header)}")
    indexed = {}
    for n, row in enumerate(rows, 2):
        check(len(row) == len(header), f"Invalid column count at record {n}")
        item, endpoint, context, *values = row
        key = (slug(item, "anonymous ID"), endpoint, slug(context, "context ID"))
        check(endpoint in ENDPOINTS, f"Unknown endpoint at record {n}")
        check(key not in indexed, f"Duplicate observation key at record {n}")
        if header == FORECAST:
            indexed[key] = tuple(numeric(v, endpoint in BINARY, False) for v in values)
        else:
            indexed[key] = numeric(values[0], endpoint in BINARY, True)
    return indexed


def loss(pairs, binary):
    """Compute exact-only loss and a lower bound using all available observations."""
    exact = []
    minimum = []
    for prediction, (value, censored) in pairs:
        if censored:
            minimum.append(max(0.0, value - prediction))
        else:
            error = (value - prediction) ** 2 if binary else abs(value - prediction)
            exact.append(error)
            minimum.append(error)
    return dict(
        n=len(pairs),
        n_exact=len(exact),
        loss=statistics.mean(exact) if exact else None,
        lower_bound=statistics.mean(minimum) if minimum else None,
    )


def summarize(pred, obs):
    check(obs.keys() <= pred.keys(), "An observation has an unregistered ID, endpoint or context")
    groups = defaultdict(list)
    for key, (a, b) in pred.items():
        groups[key[1]].append((a, b, obs.get(key)))
    result = {}
    for endpoint in ENDPOINTS:
        rows = groups[endpoint]
        binary = endpoint in BINARY
        observed = [(a, b, y) for a, b, y in rows if y is not None]
        both = [(a, b, y) for a, b, y in observed if a is not None and b is not None]
        methods = {}
        for i, name in enumerate(("a", "b")):
            methods[name] = dict(
                forecasts=sum(r[i] is not None for r in rows),
                available=loss([(r[i], r[2]) for r in observed if r[i] is not None], binary),
                paired=loss([(r[i], r[2]) for r in both], binary),
            )
        left, right = (m["paired"]["loss"] for m in methods.values())
        delta = None if left is None else left - right
        result[endpoint] = dict(
            metric="Brier" if binary else "MAE_C",
            registered=len(rows),
            observations=len(observed),
            censored=sum(y[1] for _, _, y in observed),
            methods=methods,
            paired_loss_a_minus_b=delta,
            comparison="NOT_ESTIMABLE" if delta is None else "DESCRIPTIVE",
        )
    return result


def demo_data():
    p = ["\t".join(FORECAST)]
    y = ["\t".join(OBSERVATION)]
    for endpoint in ENDPOINTS:
        rows = (
            [("0.1", "0.3", "0"), ("0.8", "0.5", "1"), ("", "0.7", "1")]
            if endpoint in BINARY
            else [("59", "58", "60"), ("72", "74", "70"), ("90", "88", ">90")]
        )
        for i, (a, b, value) in enumerate(rows):
            key = f"S{i}\t{endpoint}\tC1"
            p.append(f"{key}\t{a}\t{b}")
            y.append(f"{key}\t{value}")
    return tuple(("\n".join(data) + "\n").encode() for data in (p, y))


def summary_rows(result, scope):
    for endpoint, values in result.items():
        row = {key: val for key, val in values.items() if key != "methods"}
        for name, method in values["methods"].items():
            row[f"{name}_forecasts"] = method["forecasts"]
            for key, val in method["available"].items():
                row[f"{name}_{key}"] = val
            row[f"paired_{name}_loss"] = method["paired"]["loss"]
        row["scope"] = scope
        row["endpoint"] = endpoint
        row["paired_n_exact"] = values["methods"]["a"]["paired"]["n_exact"]
        yield {k: "NA" if v is None else v for k, v in row.items()}


def assess(out, predictions=None, outcomes=None, demo=False, anchor=None):
    """Record a forecast digest before reading outcomes. Retain aggregate results only."""
    check(not demo or (outcomes is None and anchor is None), "Use --demo alone")
    check(not anchor or outcomes is not None, "Provide --anchor only when evaluating outcomes")
    if demo:
        raw, observed = demo_data()
    else:
        raw = predictions.read_bytes()
    forecast = parse(raw, FORECAST)
    check(forecast, "Register at least one observation key")
    manifest = dict(
        schema=1,
        synthetic=demo,
        rows=len(forecast),
        forecast_sha256=hashlib.sha256(raw).hexdigest(),
        scorer_sha256=digest(Path(__file__)),
    )
    seal = fingerprint(manifest)
    if outcomes is None:
        out.mkdir(parents=True, exist_ok=False)
        save(out / "lock.json", manifest)
        if not demo:
            return dict(status="LOCKED", fingerprint=seal)
    check(manifest == read_json(out / "lock.json"), "Forecast table or scoring code changed")
    check(anchor is None or seal == anchor, "Independent fingerprint mismatch")
    if not demo:
        observed = outcomes.read_bytes()
    result = summarize(forecast, parse(observed, OBSERVATION))
    report = dict(
        status="SYNTHETIC" if demo else "RETROSPECTIVE",
        fingerprint=seal,
        independent_anchor_checked=anchor is not None,
        outcome_sha256=hashlib.sha256(observed).hexdigest(),
        endpoints=result,
    )
    folder = out / "results"
    folder.mkdir(exist_ok=False)
    columns = (
        "scope endpoint metric registered observations censored a_forecasts a_n a_n_exact a_loss "
        "a_lower_bound b_forecasts b_n b_n_exact b_loss b_lower_bound paired_n_exact "
        "paired_a_loss paired_b_loss paired_loss_a_minus_b comparison"
    )
    table(folder / "metrics.tsv", columns, summary_rows(result, report["status"]))
    save(folder / "assessment.json", report)
    return report
