"""Reconstruct the ProteinGym reference tables from the specified release of the source data."""

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "examples/verification/proteingym"
ASSAY_SHA = "f432423b87f79ac9778dfac86e3d95be041d246bc618dc0a406b35b0b7466437"
SUMMARY_SHA = "ee61a7c09efbfbd8d9a6c9355092c798032a578fa58c6f6256b5da8778555fd4"


def pinned_csv(path, expected):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"{path.name} differs from the pinned release")
    return csv.DictReader(io.StringIO(raw.decode("utf-8"), newline=""))


def encode(rows):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def rebuild(assays, published, out):
    reader = pinned_csv(assays, ASSAY_SHA)
    methods = reader.fieldnames[1:-5]
    rows = list(reader)
    means = {r["Model_name"]: r["Average_Spearman"] for r in pinned_csv(published, SUMMARY_SHA)}
    if len(methods) != 97 or set(methods) != set(means):
        raise ValueError("Unexpected method columns")

    def ids(key, prefix):
        names = sorted({r[key] for r in rows})
        return {name: f"{prefix}{i:03d}" for i, name in enumerate(names, 1)}

    units = ids("UniProt ID", "U")
    observations = ids("DMS ID", "A")
    records = [("series", "category", "unit", "observation", "rho")]
    references = [("series", "metric", "recorded")]
    for i, method in enumerate(methods, 1):
        series = f"M{i:03d}"
        references.append((series, "rho", means[method]))
        for row in rows:
            records.append(
                (
                    series,
                    row["Selection Type"],
                    units[row["UniProt ID"]],
                    observations[row["DMS ID"]],
                    row[method],
                )
            )
    config = (SOURCE / "public.json").read_bytes()
    spec = json.loads(config)
    tables = {"rows": encode(records), "reference": encode(references)}
    for key, data in tables.items():
        if hashlib.sha256(data).hexdigest() != spec["sha256"][key]:
            raise ValueError(f"Rebuilt {key} checksum does not match")
    out.mkdir(parents=True, exist_ok=False)
    for key, data in tables.items():
        (out / spec[key]).write_bytes(data)
    (out / "public.json").write_bytes(config)
    license_name = "ProteinGym_LICENSE.txt"
    (out / license_name).write_bytes((SOURCE / license_name).read_bytes())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--assays", type=Path, required=True)
    cli.add_argument("--published", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True, help="New directory")
    args = cli.parse_args()
    try:
        rebuild(args.assays, args.published, args.out)
    except (ValueError, OSError) as exc:
        cli.exit(1, f"Rebuild failed: {exc}\n")
    print(f"Verified both tables in {args.out}")
