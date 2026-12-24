"""Report the coverage and scope of observations in an existing protein archive."""

import csv
import hashlib
import io
from collections import Counter
from html import escape
from pathlib import Path

from .biophysics import COLUMNS, COVERAGE, PROPERTIES, biophysical_evidence
from .io import check, read_json, save, slug, table, writing

ENDPOINTS = {
    "solubility": "Amount dissolved or a qualitative solubility call under stated conditions.",
    "soluble_expression": "Soluble material recovered in the specified expression system.",
    "aggregation": "The recorded assay defines the aggregation endpoint and its time scale.",
    "thermal_stability": "Thermal transitions depend on the measured signal and assay conditions.",
    "oligomeric_state": "The reported assembly applies to the construct and conditions examined.",
}
BY_INPUT = "job candidate property predictions measurements status"


def _registry(path):
    data = path.read_bytes()
    reader = csv.reader(
        io.StringIO(data.decode("utf-8-sig"), newline=""), delimiter="\t", strict=True
    )
    jobs, labels = {}, set()
    try:
        header = next(reader, [])
        check("job" in header and len(header) == len(set(header)), "Expected a unique job column")
        for fields in reader:
            if not fields:
                continue
            check(len(fields) == len(header), f"Invalid registry row {reader.line_num}")
            row = dict(zip(header, fields))
            job = slug(row["job"], "job")
            check(job not in jobs, f"Duplicate job {job}")
            candidate = ""
            if "candidate" in row:
                candidate = slug(row["candidate"], "candidate")
                check(candidate not in labels, f"Duplicate candidate {candidate}")
                labels.add(candidate)
            jobs[job] = candidate
    except csv.Error as exc:
        raise ValueError(f"Malformed registry. {exc}") from exc
    return jobs, hashlib.sha256(data).hexdigest()


def _counts(jobs, rows):
    counts = Counter((r["job"], r["property"], r["evidence"]) for r in rows)
    for job, candidate in jobs.items():
        for prop in PROPERTIES:
            predicted = counts[job, prop, "predicted"]
            measured = counts[job, prop, "measured"]
            if predicted and measured:
                status = "both"
            elif predicted:
                status = "predicted_only"
            elif measured:
                status = "measured_only"
            else:
                status = "unreported"
            yield dict(
                job=job,
                candidate=candidate,
                property=prop,
                predictions=predicted,
                measurements=measured,
                status=status,
            )


def _html_table(f, headers, rows):
    def cells(tag, fields):
        return "".join(f"<{tag}>{escape(str(v))}</{tag}>" for v in fields)

    f.write(
        '<div class="scroll"><table><thead><tr>' + cells("th", headers) + "</tr></thead><tbody>"
    )
    for values in rows:
        f.write("<tr>" + cells("td", values) + "</tr>")
    f.write("</tbody></table></div>")


def write_evidence(dest, jobs, rows, stats, *, synthetic=False, page="biophysics.html"):
    """Keep source values and replicates intact, including censored observations."""
    table(dest / "biophysics.tsv", COLUMNS, rows)
    table(dest / "biophysics_coverage.tsv", COVERAGE, stats["coverage"])
    cells = list(_counts(jobs, rows))
    table(dest / "biophysics_by_input.tsv", BY_INPUT, cells)
    with writing(dest / page) as f:
        f.write("""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Biophysical evidence · DesignChord</title>
<style>
body{background:#f5f8f8;color:#173746;font:15px/1.55 system-ui,sans-serif;margin:0}
main{margin:auto;max-width:1160px;padding:3rem 4vw}h1{font-size:2.25rem;letter-spacing:-.035em}
h2{margin-top:2.3rem;font-size:1.3rem}header,a{color:#06645c;font-weight:650}
p{max-width:86ch}aside{background:#fff0c7;padding:1rem}.scroll{overflow:auto;border:1px solid #d9e5e5}
table{width:100%;border-collapse:collapse;background:white;font-variant-numeric:tabular-nums}
td,th{padding:.7rem .85rem;text-align:left;border-bottom:1px solid #e2ebeb;vertical-align:top}
th{background:#e0f1ed;white-space:nowrap}td{overflow-wrap:anywhere;min-width:4em}
td:first-child{white-space:nowrap}tbody tr:hover{background:#f3fbfb}
nav{display:flex;flex-wrap:wrap;gap:1rem;margin:1.5rem 0}small{overflow-wrap:anywhere}
@media print{main{padding:0}table{font-size:9pt}tr{break-inside:avoid}nav{display:none}}
</style></head><body><main><header>DesignChord &nbsp; / &nbsp; Archived observations</header>
<h1>Biophysical evidence</h1>""")
        if synthetic:
            f.write(
                "<aside>Synthetic demonstration. These records have no biological interpretation.</aside>"
            )
        f.write(
            f"<p>{len(jobs)} registered inputs · {len(rows)} observations · "
            f"{len(PROPERTIES)} endpoints</p>"
        )
        f.write(
            "<p>Each input contributes once per endpoint. An unreported outcome is unknown. "
            "The presence of both evidence types establishes neither comparable conditions "
            "nor predictive accuracy. This report generates no new predictions.</p>"
        )
        _html_table(
            f,
            ["Endpoint", "Measured only", "Predicted only", "Both", "Unreported", "Scope"],
            (
                [
                    PROPERTIES[c["property"]],
                    c["measured_only"],
                    c["predicted_only"],
                    c["both"],
                    c["unreported"],
                    ENDPOINTS[c["property"]],
                ]
                for c in stats["coverage"]
            ),
        )
        f.write(
            '<nav><a href="biophysics_by_input.tsv">Coverage by input</a>'
            '<a href="biophysics_coverage.tsv">Coverage by endpoint</a>'
            '<a href="biophysics.tsv">All observations</a></nav>'
        )
        for kind, title, context, filename in (
            ("predicted", "Reported predictions", "Reported model scope", "predictions.tsv"),
            ("measured", "Experimental records", "Assay conditions", "measurements.tsv"),
        ):
            subset = [row for row in rows if row["evidence"] == kind]
            table(dest / filename, COLUMNS, subset)
            f.write(f"<h2>{title} ({len(subset)})</h2>")
            if not subset:
                f.write("<p>No records of this type were supplied.</p>")
                continue
            _html_table(
                f,
                ["Input", "Property", "Value", "Unit", context, "Source", "Replicate"],
                (
                    [
                        r["job"],
                        PROPERTIES[r["property"]],
                        r["value"],
                        r["unit"],
                        r["context"],
                        r["source"],
                        r["replicate"],
                    ]
                    for r in subset
                ),
            )
            f.write(f'<p><a href="{filename}">Download {filename}</a></p>')
        f.write(
            "<h2>Input coverage</h2><p>Cells indicate the evidence available for each input. "
            "Replicate identifiers remain in the observation tables.</p>"
        )
        labels = {
            (cell["job"], cell["property"]): cell["status"].replace("_", " ") for cell in cells
        }
        _html_table(
            f,
            ["Input", "Candidate", *PROPERTIES.values()],
            (
                [
                    job,
                    candidate or "—",
                    *(labels[job, prop] for prop in PROPERTIES),
                ]
                for job, candidate in jobs.items()
            ),
        )
        if stats["source_sha256"]:
            f.write(
                f"<p><small>Observation table SHA-256 &nbsp; {stats['source_sha256']}</small></p>"
            )
        f.write("</main></body></html>")


def archive(input_path, out, biophysics=None, *, synthetic=False):
    """Use the original registry as denominator, even when observations are unavailable."""
    source = Path(input_path).resolve()
    if source.is_dir():
        choices = [
            source / name for name in ("mapping.tsv", "jobs.tsv") if (source / name).is_file()
        ]
        check(len(choices) == 1, "Specify a single mapping.tsv or jobs.tsv registry")
        source = choices[0]
    jobs, checksum = _registry(source)
    if biophysics is None:
        sibling = source.with_name("biophysics.tsv")
        if sibling.exists() or sibling.is_symlink():
            biophysics = sibling
    plan = source.with_name("plan.json")
    if source.name == "jobs.tsv" and plan.is_file():
        metadata = read_json(plan)
        check(isinstance(metadata, dict), "Invalid plan metadata")
        synthetic = synthetic or bool(metadata.get("demo"))
    rows, evidence = biophysical_evidence(biophysics, jobs)
    dest = Path(out)
    check(not dest.exists() and not dest.is_symlink(), "Use a new output directory")
    dest.mkdir(parents=True)
    write_evidence(dest, jobs, rows, evidence, synthetic=synthetic, page="index.html")
    stats = dict(
        jobs=len(jobs),
        registry_sha256=checksum,
        synthetic=synthetic,
        model_invocations=0,
        biophysics=evidence,
    )
    save(dest / "status.json", stats)
    return stats
