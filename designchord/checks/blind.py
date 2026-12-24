"""Check that an anonymous record has not changed, using a separately held digest.

Input is a small JSON metadata object on stdin. No file path is accepted.
This utility cannot infer labels or performance and does not verify file contents.
"""

import argparse
import hashlib
import json
import re
import sys

from designchord.checks.labels import register

FIELDS = {"study", "revision", "protocol_digest", "results_digest", "labels"}


def unique_keys(items):
    record = dict(items)
    if len(record) != len(items):
        raise ValueError("duplicate metadata key")
    return record


def check_record(record, anchor=None):
    if not isinstance(record, dict) or set(record) != FIELDS:
        raise ValueError("only the five anonymous metadata fields are accepted")
    plan = register(record["study"], record["revision"], record["labels"])
    for key in ("protocol_digest", "results_digest"):
        if not isinstance(record[key], str) or not re.fullmatch("[a-f0-9]{64}", record[key]):
            raise ValueError("expected a lowercase SHA-256 digest")
    if anchor is not None and not re.fullmatch("[a-f0-9]{64}", anchor):
        raise ValueError("invalid independent reference digest")
    raw = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    fingerprint = hashlib.sha256(b"study-audit-metadata-v1\n" + raw).hexdigest()
    state = "recorded" if anchor is None else ("unchanged" if anchor == fingerprint else "changed")
    return {
        "schema": 1,
        "fingerprint": fingerprint,
        "metadata": state,
        "count": plan["count"],
        "source_files_read": 0,
        "source_verified": False,
        "outcome": "not_evaluated",
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--anchor", help="Previously retained fingerprint from the same study")
    a = p.parse_args()
    try:
        raw = sys.stdin.buffer.read(65537)
        if len(raw) > 65536:
            raise ValueError("expected metadata only")
        result = check_record(
            json.loads(raw.decode("utf8"), object_pairs_hook=unique_keys), a.anchor
        )
    except (TypeError, ValueError, RecursionError) as e:
        print(f"Invalid metadata: {e}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 2 if result["metadata"] == "changed" else 0


if __name__ == "__main__":
    sys.exit(main())
