"""Summarize existing biophysical evidence independently of structural predictions."""

import csv
import hashlib
import io
import math
from pathlib import Path

from .io import check

PROPERTIES = {
    "solubility": "Solubility",
    "soluble_expression": "Soluble expression",
    "aggregation": "Aggregation",
    "thermal_stability": "Thermal stability",
    "oligomeric_state": "Oligomeric state",
}
COLUMNS = "job property evidence value unit context source replicate"
COVERAGE = "property inputs measured_only predicted_only both unreported"
MISSING = {"", "na", "n/a", "nan", "none", "null", "unknown", "-", "—"}


def _records(data, jobs):
    """Validate the table before opening any report output for writing."""
    rows = csv.reader(
        io.StringIO(data.decode("utf-8-sig"), newline=""), delimiter="\t", strict=True
    )
    header = next(rows, [])
    check(sorted(header) == sorted(COLUMNS.split()), f"Expected biophysical fields {COLUMNS}")
    seen = set()
    for fields in rows:
        if not fields:
            continue
        label = f"Biophysical evidence, line {rows.line_num}"
        check(len(fields) == len(header), f"{label}. Incorrect field count")
        row = dict(zip(header, (field.strip() for field in fields)))
        for key, value in row.items():
            check(value and value.isprintable(), f"{label}. Missing or invalid {key}")
            if key not in ("job", "value"):
                check(value[0] not in "=+-@", f"{label}. Invalid {key}")
        check(row["job"] in jobs, f"{label}. Unknown job")
        check(row["property"] in PROPERTIES, f"{label}. Unknown property")
        check(row["evidence"] in ("measured", "predicted"), f"{label}. Invalid evidence type")
        for key in ("value", "unit", "context", "source"):
            check(row[key].casefold() not in MISSING, f"{label}. Missing {key}")
        value = row["value"]
        if row["unit"] == "category":
            check(value[0] not in "=+-@", f"{label}. Invalid category")
        else:
            try:
                # Retain the inequality in the original record. A bound is not a point estimate.
                number = float(value[1:] if value[0] in "<>≤≥" else value)
            except ValueError as exc:
                raise ValueError(f"{label}. Expected a number or the unit 'category'") from exc
            check(math.isfinite(number), f"{label}. Nonfinite value")
        key = tuple(
            row[k] for k in ("job", "property", "evidence", "context", "source", "replicate")
        )
        check(key not in seen, f"{label}. Duplicate observation")
        seen.add(key)
        yield row


def biophysical_evidence(path, jobs):
    """Count each planned input once per endpoint, irrespective of replication."""
    data = Path(path).read_bytes() if path is not None else None
    try:
        rows = list(_records(data, jobs)) if data is not None else []
    except csv.Error as exc:
        raise ValueError(f"Malformed biophysical evidence table. {exc}") from exc

    observed = {key: {"measured": set(), "predicted": set()} for key in PROPERTIES}
    for row in rows:
        observed[row["property"]][row["evidence"]].add(row["job"])

    coverage = []
    for prop, groups in observed.items():
        measured, predicted = groups["measured"], groups["predicted"]
        coverage.append(
            dict(
                property=prop,
                inputs=len(jobs),
                measured_only=len(measured - predicted),
                predicted_only=len(predicted - measured),
                both=len(measured & predicted),
                unreported=len(jobs) - len(measured | predicted),
            )
        )
    return rows, dict(
        records=len(rows),
        source_sha256=hashlib.sha256(data).hexdigest() if data is not None else None,
        coverage=coverage,
    )
