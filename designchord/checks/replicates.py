"""Compare standard errors across observations and clusters of equal size.

The study protocol determines which observations count as independent replicates."""

import argparse
import csv
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path

from designchord.checks.table import (
    finite,
    mean_sd,
    natural_path_key,
    open_text,
    quality_rows,
    require,
    write_report,
)


def sensitivity(path, group, cluster, point, value):
    fields = (group, cluster, point, value)
    require(len(set(fields)) == 4, "four distinct columns required")
    data = defaultdict(lambda: defaultdict(dict))
    with open_text(path) as f:
        reader = csv.DictReader(f, delimiter="\t", strict=True)
        require(set(fields).issubset(reader.fieldnames or []), "missing columns")
        require(len(set(reader.fieldnames)) == len(reader.fieldnames), "duplicate columns")
        for i, row in enumerate(reader, 2):
            require(None not in row and None not in row.values(), f"row {i}: uneven columns")
            key, unit, idx, v = [row[k].strip() for k in fields]
            require(key and unit and idx, f"row {i}: missing identifier")
            require(idx not in data[key][unit], f"row {i}: duplicate observation")
            data[key][unit][idx] = finite(v, f"row {i}")
    require(data, "empty table")
    records = []
    for name in sorted(data, key=natural_path_key):
        blocks = data[name]
        sizes = {len(v) for v in blocks.values()}
        require(
            len(blocks) >= 2 and len(sizes) == 1 and min(sizes) >= 2,
            f"{name}: balanced repeats required, minimum 2 x 2",
        )
        values = [x for block in blocks.values() for x in block.values()]
        means = [statistics.fmean(block.values()) for block in blocks.values()]
        se_by_row = statistics.stdev(values) / math.sqrt(len(values))
        se_by_cluster = statistics.stdev(means) / math.sqrt(len(means))
        require(
            math.isclose(
                statistics.fmean(values),
                statistics.fmean(means),
                rel_tol=1e-12,
                abs_tol=1e-12,
            ),
            "means disagree",
        )
        records.append(
            {
                "group": name,
                "clusters": len(blocks),
                "n": len(values),
                "se_rows": se_by_row,
                "se_clusters": se_by_cluster,
                "ratio": se_by_cluster / se_by_row if se_by_row else None,
            }
        )
    ratios = [r["ratio"] for r in records if r["ratio"] is not None]
    mean, sd = mean_sd(ratios)
    return {
        "value": value,
        "cluster": cluster,
        "groups": len(data),
        "undefined": len(data) - len(ratios),
        "above_one": sum(x > 1 for x in ratios),
        "mean_ratio": mean,
        "sd_ratio": sd,
        "median_ratio": statistics.median(ratios) if ratios else None,
        "min_ratio": min(ratios, default=None),
        "max_ratio": max(ratios, default=None),
        "details": records,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("table", type=Path, help="TSV file, optionally gzip-compressed")
    p.add_argument("--out", type=Path, help="New directory for summary.json and replicates.tsv")
    for field in ("group", "cluster", "point", "value"):
        p.add_argument("--" + field, required=True)
    opts = p.parse_args()
    try:
        result = sensitivity(opts.table, opts.group, opts.cluster, opts.point, opts.value)
        if opts.out:
            write_report(
                opts.out,
                result,
                "replicates.tsv",
                ("group", "clusters", "n", "se_rows", "se_clusters", "ratio"),
                quality_rows(result["details"]),
            )
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, OSError, csv.Error, OverflowError) as e:
        p.error(str(e))
