"""Describe agreement contrasts from archived study-level kappa estimates."""

import csv
import hashlib
import io
import math
from importlib.resources import files

from designchord.io import check, save, slug, table, writing

HEADER = ("kind", "left", "right", "mean_kappa", "sd")
STUDY = {
    "citation": "Prosperi et al., npj Digital Medicine (2026), Figures 1–2 and Results",
    "doi": "10.1038/s41746-026-02771-7",
    "statistic": "Fleiss’ κ (Conger’s exact procedure)",
    "questions": 60,
    "repetitions": 5,
    "prompt": "context-simple",
    "reference": "Model-generated scenario answers",
}


def parse(raw):
    """Validate one study. A pair is unordered, even if the archive lists it twice."""
    rows = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), delimiter="\t", strict=True)
    check(tuple(next(rows, ())) == HEADER, f"Expected columns {', '.join(HEADER)}")
    seen = set()
    records = []
    for n, row in enumerate(rows, 2):
        check(len(row) == len(HEADER), f"Expected five columns on line {n}")
        kind, left, right, mean, sd = row
        check(kind in ("within", "between", "reference"), f"Unknown comparison on line {n}")
        slug(left, "model ID")
        if kind == "between":
            slug(right, "second model ID")
            check(left != right, f"Self-comparison on line {n}")
        else:
            check(not right, f"Unexpected second model on line {n}")
        key = (kind, *sorted((left, right)))
        check(key not in seen, f"Duplicate comparison on line {n}")
        seen.add(key)
        try:
            mean = float(mean)
            sd = float(sd) if sd else None
        except ValueError as exc:
            raise ValueError(f"Invalid numeric field on line {n}") from exc
        check(-1 <= mean <= 1, f"Kappa outside [-1, 1] on line {n}")
        # A sample SD can exceed one, but never the full range of kappa.
        check(sd is None or 0 <= sd <= 2, f"Invalid standard deviation on line {n}")
        records.append(dict(kind=kind, left=left, right=right, mean_kappa=mean, sd=sd))
    return records


def analyze(records):
    within = {r["left"]: r["mean_kappa"] for r in records if r["kind"] == "within"}
    contrasts = []
    for r in records:
        left, right = r["left"], r["right"]
        check(left in within and (not right or right in within), "Missing within-model estimate")
        if r["kind"] == "between":
            # Separate contrasts preserve differences in repeatability. The published
            # marginal SDs cannot determine a paired standard error.
            contrasts.append(
                dict(
                    left=left,
                    right=right,
                    left_gap=round(within[left] - r["mean_kappa"], 12),
                    right_gap=round(within[right] - r["mean_kappa"], 12),
                )
            )
    check(contrasts, "At least one between-model comparison is required")
    return dict(
        models=len(within),
        possible_pairs=math.comb(len(within), 2),
        missing_sd=sum(r["sd"] is None for r in records),
        comparisons=records,
        contrasts=contrasts,
    )


def report(source, out, *, lang="en", synthetic=False):
    from .consensus_view import render

    check(lang in ("en", "zh"), "Expected language en or zh")
    check(not synthetic or source is None, "Select a single input")
    origin = "ARCHIVE"
    if source is None:
        origin = "SYNTHETIC" if synthetic else "PUBLISHED"
        resource = "synthetic_agreement.tsv" if synthetic else "prosperi.tsv"
        source = files(__package__).joinpath(resource)
    raw = source.read_bytes()
    stats = analyze(parse(raw))
    stats.update(
        source=origin,
        study=STUDY if origin == "PUBLISHED" else None,
        input_sha256=hashlib.sha256(raw).hexdigest(),
    )
    html = render(stats, lang)
    out.mkdir(parents=True, exist_ok=False)
    save(out / "summary.json", stats)
    table(out / "contrasts.tsv", "left right left_gap right_gap", stats["contrasts"])
    with writing(out / "index.html") as handle:
        handle.write(html)
    return stats
