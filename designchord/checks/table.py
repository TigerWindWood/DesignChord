"""Recalculate grouped statistics and compare them with archived estimates."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import re
import statistics
import sys
import zlib
from collections import Counter, defaultdict
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

OPERATIONS = {"mean": statistics.fmean, "median": statistics.median, "sum": math.fsum}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def finite(text, key):
    try:
        x = float(text)
    except (ValueError, TypeError):
        raise ValueError(f"{key}: invalid number") from None
    require(math.isfinite(x), f"{key}: non-finite number")
    return x


def mean_sd(values):
    """Leave the mean blank for no observations and the sample SD blank for fewer than two."""
    if not values:
        return None, None
    return statistics.mean(values), statistics.stdev(values) if len(values) > 1 else None


def natural_path_key(value):
    """Compare digit groups numerically, breaking ties by the original spelling."""
    text = str(value)
    parts = re.split(r"([0-9]+)", text)
    # Only odd positions contain digits. Compare without a limit on integer length.
    for i in range(1, len(parts), 2):
        digits = parts[i].lstrip("0")
        parts[i] = (len(digits), digits)
    return tuple(parts), text


def natural_fields(fields):
    return tuple(natural_path_key(field) for field in fields)


@contextmanager
def open_text(path, *, raw=None):
    """Read plain or gzip text, optionally from the exact bytes used for a checksum."""
    path = Path(path)
    source = path.open("rb") if raw is None else io.BytesIO(raw)
    with source:
        payload = source
        if path.suffix.lower() == ".gz":
            payload = gzip.GzipFile(fileobj=source, mode="rb")
        try:
            with io.TextIOWrapper(payload, encoding="utf-8-sig", newline="") as stream:
                yield stream
        except (gzip.BadGzipFile, EOFError, zlib.error) as exc:
            raise ValueError(f"{path.name}: invalid or truncated gzip file") from exc


def load(folder, config, name, columns, hashes):
    p = folder / config[name]
    raw = p.read_bytes()
    hashes[name] = hashlib.sha256(raw).hexdigest()
    expected = config.get("sha256", {}).get(name)
    if expected is not None:
        require(hashes[name] == expected, f"{p.name}: file hash differs from frozen copy")
    with open_text(p, raw=raw) as stream:
        table = csv.DictReader(stream, delimiter="\t", strict=True)
        head = table.fieldnames or []
        require(len(set(head)) == len(head), f"{p.name}: duplicate header")
        missing = set(columns) - set(head)
        require(not missing, f"{p.name}: missing columns {sorted(missing)}")
        for i, record in enumerate(table, 2):
            require(
                None not in record and None not in record.values(),
                f"{p.name}:{i}: ragged row",
            )
            yield f"{p.name}:{i}", {k: v.strip() for k, v in record.items()}


def key_of(r, fields, where):
    key = tuple(r[c] for c in fields)
    require(all(key), f"{where}: empty identifier")
    return key


def collapse(entries, identity, levels, stats):
    remaining = list(identity)
    for level, stat in zip(levels, stats):
        keep = [i for i, col in enumerate(remaining) if col not in level]
        groups = defaultdict(list)
        for key, value in entries.items():
            groups[tuple(key[i] for i in keep)].append(value)
        entries = {k: OPERATIONS[stat](v) for k, v in groups.items()}
        remaining = [remaining[i] for i in keep]
    return entries[()]


def audit(filename):
    filename = Path(filename)
    config_bytes = filename.read_bytes()
    with open_text(filename, raw=config_bytes) as stream:
        cfg = json.load(stream)
    require(cfg["version"] == 1, "unsupported config version")
    group, ident = cfg["group"], cfg["identity"]
    measures = cfg["metrics"]
    levels, stats = cfg["levels"], cfg["statistics"]
    names = group + ident + list(measures)
    require(
        group and ident and measures and len(set(names)) == len(names),
        "empty or overlapping fields",
    )
    require(
        not set(group)
        & {
            "metric",
            "recorded",
            "recomputed",
            "missing",
            "raw_mean",
            "abs_error",
            "status",
            "n",
        },
        "reserved field name",
    )
    require(cfg["missing"] in ("fail", "report"), "invalid missing policy")
    require(
        all(levels) and sorted(name for level in levels for name in level) == sorted(ident),
        "levels must cover each identity field once",
    )
    require(
        len(levels) == len(stats) and all(s in OPERATIONS for s in stats),
        "invalid statistic",
    )
    tol = finite(cfg["tolerance"], "tolerance")
    require(tol >= 0, "negative tolerance")
    grid = {}
    if "grid" in cfg:
        require(set(cfg["grid"]) == set(ident), "grid must specify all identity axes")
        for axis in ident:
            keys = cfg["grid"][axis]
            require(
                isinstance(keys, list)
                and keys
                and all(isinstance(x, str) and x and x == x.strip() for x in keys)
                and len(set(keys)) == len(keys),
                f"invalid grid axis {axis}",
            )
            grid[axis] = set(keys)
    for field, limits in measures.items():
        require(isinstance(limits, list) and len(limits) == 2, f"invalid bounds for {field}")
        lo, hi = limits
        for limit in limits:
            if limit is not None:
                require(
                    type(limit) in (int, float) and math.isfinite(limit),
                    f"invalid bounds for {field}",
                )
        require(lo is None or hi is None or lo <= hi, f"reversed bounds for {field}")
    isolation = cfg.get("isolation")
    splits = {}
    if "isolation" in cfg:
        require(isinstance(isolation, dict), "invalid isolation rule")
        split_field = isolation["partition"]
        fields = isolation["keys"]
        parts = isolation["partitions"]
        require(
            isinstance(split_field, str)
            and split_field
            and isinstance(fields, list)
            and fields
            and len(set(fields)) == len(fields)
            and split_field not in fields
            and all(isinstance(x, str) and x for x in fields),
            "invalid partition key",
        )
        require(
            isinstance(parts, list)
            and len(set(parts)) == len(parts) >= 2
            and all(isinstance(x, str) and x for x in parts),
            "invalid partitions",
        )
        names = sorted(set(names + [split_field] + fields))
    records = defaultdict(dict)
    declared = {}
    hashes = {}
    counts = Counter()
    seen = set()
    for where, r in load(filename.parent, cfg, "reference", group + ["metric", "recorded"], hashes):
        g = key_of(r, group, where)
        k = (g, r["metric"])
        require(
            k not in declared and r["metric"] in measures,
            f"{where}: duplicate or unknown endpoint {k}",
        )
        declared[k] = finite(r["recorded"], where)
    require(declared, "empty reference")
    for where, r in load(filename.parent, cfg, "rows", names, hashes):
        g = key_of(r, group, where)
        unit = key_of(r, ident, where)
        if isolation:
            obj = key_of(r, fields, where)
            part = r[split_field]
            require(part in parts, f"{where}: unknown partition")
            prior = splits.setdefault(obj, part)
            require(prior == part, f"{where}: split leakage {obj} in {prior} and {part}")
        for axis, allowed in grid.items():
            require(r[axis] in allowed, f"{where}: unexpected grid value {axis}={r[axis]}")
        require((g, unit) not in seen, f"{where}: duplicate record {g}/{unit}")
        seen.add((g, unit))
        counts[g] += 1
        for field, (low, high) in measures.items():
            k = (g, field)
            require(k in declared, f"{where}: undeclared group {k}")
            if not r[field] and cfg["missing"] == "report":
                continue
            x = finite(r[field], f"{where} {field}")
            require(
                (low is None or low <= x) and (high is None or x <= high),
                f"{where}: {field} outside bounds",
            )
            records[k][unit] = x
    if isolation:
        require(set(splits.values()) == set(parts), "a declared partition has no rows")
    if cfg.get("expected_rows") is not None:
        require(
            len(seen) == cfg["expected_rows"],
            f"expected {cfg['expected_rows']} rows, got {len(seen)}",
        )
    if cfg.get("per_group") is not None:
        for g, count in counts.items():
            require(count == cfg["per_group"], f"{g}: unexpected row count {count}")
    if grid:
        size = math.prod(len(keys) for keys in grid.values())
        for g, count in counts.items():
            require(count == size, f"{g}: incomplete grid, got {count} of {size}")
    require(
        set(records) == set(declared),
        f"absent or entirely missing endpoint: {sorted(set(declared) - set(records))[:4]}",
    )
    checks = []
    for k in sorted(declared, key=lambda k: natural_fields((*k[0], k[1]))):
        num = declared[k]
        g, field = k
        values = records[k]
        value = finite(collapse(values, ident, levels, stats), str(k))
        error = finite(abs(num - value), str(k))
        checks.append(
            dict(
                zip(group, g),
                metric=field,
                n=len(values),
                missing=counts[g] - len(values),
                recorded=num,
                recomputed=value,
                raw_mean=statistics.fmean(values.values()),
                abs_error=error,
                status="match" if error <= tol else "different",
            )
        )
    return {
        "project": cfg["name"],
        "revision": cfg.get("revision", ""),
        "partition_units": dict(sorted(Counter(splits.values()).items())) if isolation else None,
        "source": cfg.get("source", ""),
        "config_sha256": hashlib.sha256(config_bytes).hexdigest(),
        "files": hashes,
        "rows": len(seen),
        "groups": len(counts),
        "checks": len(checks),
        "differences": sum(r["status"] != "match" for r in checks),
        "missing_values": sum(r["missing"] for r in checks),
        "max_error": max(r["abs_error"] for r in checks),
        "tolerance": tol,
    }, checks


def quality_rows(rows):
    """Format diagnostic TSV cells while preserving full precision in the JSON report."""

    def cell(value):
        if value is None:
            return ""
        if isinstance(value, float):
            require(math.isfinite(value), "non-finite result in diagnostic table")
            return format(value, ".10g")
        if isinstance(value, (list, tuple, dict)):
            return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        return value

    for row in rows:
        yield {key: cell(value) for key, value in row.items()}


def write_report(directory, summary, filename, columns, rows):
    """Publish both files together without reusing an existing report directory."""
    directory = Path(directory)
    require(Path(filename).name == filename and filename.endswith(".tsv"), "invalid TSV name")
    directory.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=directory.parent, prefix=".writing-") as tmp:
        staged = Path(tmp) / "report"
        staged.mkdir()
        with (staged / filename).open("x", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, columns, delimiter="\t", lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        with (staged / "summary.json").open("x", encoding="utf-8", newline="") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
            f.write("\n")
        if directory.exists() or directory.is_symlink():
            raise FileExistsError(f"Report directory already exists: {directory}")
        staged.rename(directory)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("config", type=Path, help="JSON configuration, optionally gzip-compressed")
    p.add_argument(
        "--out",
        type=Path,
        help="New output directory for summary.json and comparison.tsv",
    )
    a = p.parse_args()
    try:
        summary, rows = audit(a.config)
        if a.out:
            write_report(a.out, summary, "comparison.tsv", list(rows[0]), rows)
        print(json.dumps(summary, ensure_ascii=False))
        return 2 if summary["differences"] else 0
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        csv.Error,
        AttributeError,
        OverflowError,
    ) as exc:
        print(f"Validation error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
