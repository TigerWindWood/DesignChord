"""Compare paired run times under matched workloads and resource allocations."""

import argparse
import csv
import json
import statistics
from pathlib import Path

from designchord.checks.table import (
    finite,
    mean_sd,
    natural_fields,
    open_text,
    quality_rows,
    require,
    write_report,
)

COLUMNS = (
    "run",
    "case",
    "pair",
    "method",
    "workload",
    "device",
    "budget",
    "clock",
    "state",
    "seconds",
)


def compare(path):
    with open_text(path) as stream:
        reader = csv.DictReader(stream, delimiter="\t", strict=True)
        cols = reader.fieldnames or []
        require(
            len(cols) == len(set(cols)) and set(COLUMNS) <= set(cols),
            "invalid timing header",
        )
        return _pair_summary(reader)


def _pair_summary(rows):
    seen = set()
    pairs = {}
    totals = {k: 0 for k in ("fresh", "reused", "failed")}
    for i, r in enumerate(rows, 2):
        require(None not in r and None not in r.values(), f"line {i}: ragged row")
        r = {k: v.strip() for k, v in r.items()}
        require(all(r[k] for k in COLUMNS if k != "seconds"), f"line {i}: missing metadata")
        require(r["run"] not in seen, f"line {i}: duplicate run")
        seen.add(r["run"])
        require(
            r["method"] in ("A", "B") and r["state"] in totals,
            f"line {i}: invalid method or state",
        )
        totals[r["state"]] += 1
        if r["state"] != "fresh":
            continue
        sec = finite(r["seconds"], i)
        require(sec > 0, f"line {i}: duration must be positive")
        item = pairs.setdefault((r["case"], r["pair"]), {})
        require(r["method"] not in item, f"line {i}: duplicate fresh measurement")
        item[r["method"]] = (r, sec)
    require(seen, "empty timing table")
    details = []
    for case, rep in sorted(pairs, key=natural_fields):
        item = pairs[case, rep]
        d = {"case": case, "pair": rep, "ratio_A_over_B": None}
        if len(item) != 2:
            d["issues"] = ["incomplete"]
        else:
            (a, x), (b, y) = item["A"], item["B"]
            d["issues"] = [
                k
                for k in ("workload", "device", "budget", "clock")
                if a[k] != b[k] or a[k].lower() in {"unknown", "n/a", "na", "-", "?"}
            ]
            if not d["issues"]:
                d["ratio_A_over_B"] = finite(x / y, "duration ratio")
        details.append(d)
    ratios = [d["ratio_A_over_B"] for d in details if not d["issues"]]
    mean, sd = mean_sd(ratios)
    return {
        "rows": len(seen),
        "states": totals,
        "matched": len(ratios),
        "excluded_pairs": len(details) - len(ratios),
        "mean_pair_ratio": mean,
        "sd_pair_ratio": sd,
        "median_pair_ratio": statistics.median(ratios) if ratios else None,
        "pairs": details,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", type=Path, help="TSV file, optionally gzip-compressed")
    parser.add_argument("--out", type=Path, help="New directory for summary.json and pairs.tsv")
    opts = parser.parse_args()
    try:
        output = compare(opts.table)
        if opts.out:
            write_report(
                opts.out,
                output,
                "pairs.tsv",
                ("case", "pair", "ratio_A_over_B", "issues"),
                quality_rows(output["pairs"]),
            )
        print(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False))
        raise SystemExit(0 if output["matched"] and not output["excluded_pairs"] else 2)
    except (ValueError, OSError, csv.Error) as e:
        print(str(e))
        raise SystemExit(1)
