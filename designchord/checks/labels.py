"""Register opaque labels in memory. No input paths, filesystem access or model calls."""

import argparse
import json
import re


def register(project, revision, labels):
    """Return only a plan. The caller never supplies a filesystem location."""
    if not isinstance(labels, (list, tuple)) or not labels or len(labels) > 100000:
        raise ValueError("supply at least one label")
    values = [project, revision, *labels]
    if not all(isinstance(s, str) and re.fullmatch(r"[a-zA-Z0-9_\-]{1,80}", s) for s in values):
        raise ValueError("opaque IDs only, use letters, numbers, underscores and hyphens")
    if len(set(labels)) != len(labels):
        raise ValueError("duplicate label")
    return {
        "format": 1,
        "project": project,
        "revision": revision,
        "mode": "labels_only",
        "count": len(labels),
        "opened_inputs": 0,
        "content_verified": False,
        "inference_run": False,
        "items": [{"id": s, "status": "uninspected"} for s in labels],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project", required=True)
    p.add_argument("--revision", required=True)
    p.add_argument("labels", nargs="+")
    args = p.parse_args()
    try:
        print(json.dumps(register(args.project, args.revision, args.labels), indent=2))
    except ValueError as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
