"""Reconstruct an offline Conda package specification from a trusted local cache."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path


def _hash(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def explicit(prefix, caches, packages):
    records = {}
    for path in (prefix / "conda-meta").glob("*.json"):
        record = json.loads(path.read_text(encoding="utf-8"))
        name = record["name"]
        if name in records:
            raise ValueError(f"Multiple Conda records for {name}")
        records[name] = record

    queue = list(packages)
    needed = set()
    while queue:
        name = queue.pop()
        if name in needed or name.startswith("__"):
            continue
        if name not in records:
            raise ValueError(f"Missing Conda record for {name} in {prefix}")
        needed.add(name)
        queue.extend(spec.split()[0] for spec in records[name]["depends"])

    lines = ["@EXPLICIT"]
    for name in sorted(needed):
        record = records[name]
        fn = record["fn"]
        if not fn.endswith((".conda", ".tar.bz2")) or Path(fn).name != fn:
            raise ValueError(f"Unexpected package filename for {name}")
        if not re.fullmatch("[0-9a-f]{64}", record.get("sha256") or ""):
            raise ValueError(f"No trusted SHA-256 recorded for {fn}")
        archive = next((d / fn for d in caches if (d / fn).is_file()), None)
        if archive is None:
            raise ValueError(f"Missing archive {fn} in the specified caches")
        if _hash(archive) != record["sha256"]:
            raise ValueError(f"SHA-256 mismatch for {fn}")
        # Older Conda clients use the legacy suffix when matching packages in the cache.
        suffix = record.get("md5") or ""
        if suffix and not re.fullmatch("[0-9a-f]{32}", suffix):
            raise ValueError(f"Invalid archive record for {fn}")
        lines.append(archive.resolve().as_uri() + ("#" + suffix if suffix else ""))
    return "\n".join(lines) + "\n"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--prefix", type=Path, required=True, help="Path to the source Conda environment"
    )
    p.add_argument(
        "--cache",
        type=Path,
        action="append",
        required=True,
        help="Package cache directory (repeat for additional caches)",
    )
    p.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Path for the new private Conda manifest (.explicit)",
    )
    p.add_argument("packages", nargs="+", help="Installed Conda package names")
    args = p.parse_args()
    try:
        data = explicit(args.prefix, args.cache, args.packages)
        with args.out.open("x", encoding="utf-8") as f:
            f.write(data)
    except (KeyError, ValueError, OSError, TypeError) as exc:
        p.error(str(exc))
    print(f"Verified {len(data.splitlines()) - 1} archives. Wrote {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
