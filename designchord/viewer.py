"""Standalone run report with no third-party assets, scripts or network access."""

from html import escape

from .biophysics import PROPERTIES
from .io import writing
from .plan import sampling_summary


def _composition(f, summary):
    if not summary:
        return
    f.write("<h2>Generated sequence composition</h2>")
    if summary.get("status") != "available":
        f.write(
            "<p>No labelled generated records are available. "
            "See <code>status.json</code> for details.</p>"
        )
        return
    f.write(
        "<p>Only generated records with source labels count. "
        "Repeated proposals count each time they appear. Reference structures and "
        "replicate structure samples are excluded.</p><section>"
    )
    for label, key in [
        ("Generated records", "proposals"),
        ("Source methods", "methods"),
        ("Standard residues", "standard"),
        ("Unknown residues", "unknown"),
        ("Unlabelled records excluded", "excluded_unlabelled"),
        ("Other inputs excluded", "excluded_other"),
    ]:
        f.write(f"<article>{label}<b>{summary[key]:,}</b></article>")
    lengths = "All proposals have the same length." if summary["equal_lengths"] else "Lengths vary."
    f.write(
        f"</section><p>{lengths} Frequencies use standard residues only.</p>"
        '<nav aria-label="Sequence composition">'
        '<a href="composition/index.html">Amino acid frequency heatmap</a>'
        '<a href="composition/zh.html" lang="zh">中文热图</a>'
        '<a href="composition/composition.tsv">composition.tsv</a>'
        '<a href="composition/lengths.tsv">lengths.tsv</a></nav>'
    )


def _biophysics(f, evidence):
    f.write("<h2>Biophysical evidence</h2>")
    if not evidence["records"]:
        f.write(
            "<p>No biophysical observations were supplied. Agreement with the target backbone "
            "alone cannot establish solubility, soluble expression or stability.</p>"
        )
    else:
        f.write(
            "<p>Each input contributes once per property, regardless of the number of "
            "replicates. An input with both types of evidence may have been assessed under "
            "different conditions. Unreported properties have no recorded outcome.</p>"
            '<div class="sheet"><table><thead><tr><th>Property</th><th>Measured only</th>'
            "<th>Predicted only</th><th>Both</th><th>Unreported</th><th>All inputs</th>"
            "</tr></thead><tbody>"
        )
        for row in evidence["coverage"]:
            f.write(f"<tr><td>{escape(PROPERTIES[row['property']])}</td>")
            for col in ("measured_only", "predicted_only", "both", "unreported", "inputs"):
                f.write(f"<td>{row[col]}</td>")
            f.write("</tr>")
        f.write("</tbody></table></div>")
    f.write(
        '<nav><a href="biophysics.html">Observations and scope by input</a>'
        '<a href="biophysics.tsv">biophysics.tsv</a>'
        '<a href="biophysics_coverage.tsv">biophysics_coverage.tsv</a></nav>'
    )


def render(dest, rows, stats, plan):
    def value(x):
        return "—" if x is None else f"{x:.3f}"

    demo = stats["synthetic"]
    with writing(dest / "index.html") as f:
        f.write("""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>DesignChord · Model comparison</title><style>
*{box-sizing:border-box}body{margin:0;background:#f4f6f7;color:#132f3c;font:15px/1.55 system-ui,sans-serif}
main{max-width:1200px;margin:auto;padding:40px 4vw}header{display:flex;align-items:center;justify-content:space-between}
.brand{display:flex;align-items:center;gap:10px;font-weight:750;font-size:20px;letter-spacing:-.6px}
.mark{border-radius:50%;background:#0d766e;width:28px;height:28px;box-shadow:inset 0 0 0 7px #92ddd0}
code,small{color:#476472}h1{font-size:clamp(25px,4vw,37px);line-height:1.1;margin:48px 0 12px;letter-spacing:-1.2px}
p{max-width:850px}section,.sheet{border:1px solid #d9e4e5;border-radius:12px;background:white;overflow:auto}
section{margin:32px 0;display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr))}
article{padding:20px 23px;border-right:1px solid #e5ecee;color:#435b6a}b{display:block;font-size:30px;color:#0d665e}
table{width:100%;border-collapse:collapse;font-size:14px;font-variant-numeric:tabular-nums;white-space:nowrap}
th,td{text-align:right;padding:14px;border-bottom:1px solid #e7ecee}th{font-weight:600;background:#eaf2f4}
th:nth-child(-n+3),td:nth-child(-n+3){text-align:left}tr:hover{background:#f1fbf9}.ok{color:#056252}
.warn{color:#a1430d}nav{display:flex;flex-wrap:wrap;gap:20px;margin:28px 0}a{color:#09695e;font-weight:600}
aside{margin-top:28px;padding:14px;background:#fff2d8;color:#6f4000;border-radius:8px}
</style></head><body><main><header><div class="brand"><span class="mark"></span>DesignChord</div>""")
        f.write(f"<code>RUN &nbsp;{plan['plan_id'][:12]}</code></header>")
        if demo:
            f.write(
                "<aside>Synthetic demonstration data. These values illustrate the report format and have no biological interpretation.</aside>"
            )
        f.write("<h1>Comparison of protein sequence generation models</h1>")
        if rows and not demo:
            f.write(f"<p>{escape(sampling_summary(plan))}</p>")
        if not rows:
            f.write(
                "<aside>No inputs met the specified threshold for method overlap. The prediction set is empty.</aside>"
            )
        f.write(
            "<p>Each row represents a distinct input for structure prediction. An input qualifies "
            "as shared when all expected samples pass the report checks and the number of contributing "
            f"methods meets the specified threshold ({plan['min_methods']}). "
            "Each source label counts once per input, including across replicates.</p><section>"
        )
        for label, v in [
            ("Sequence proposals", plan["proposals"]),
            ("Selected / distinct inputs", f"{stats['jobs']} / {plan['distinct_inputs']}"),
            ("Valid / expected samples", f"{stats['samples_valid']} / {stats['samples_expected']}"),
            ("Complete results", stats["complete"]),
            ("Shared inputs", stats["shared"]),
        ]:
            f.write(f"<article>{label}<b>{v}</b></article>")
        f.write('</section><div class="sheet"><table><thead><tr>')
        for col in [
            "Job",
            "Source labels",
            "Status",
            "Samples",
            "Shared",
            "Median pTM",
            "Median ipTM",
            "Median Cα pLDDT",
            "Clash fraction",
        ]:
            f.write(f"<th>{col}</th>")
        f.write("</tr></thead><tbody>")
        for row in rows:
            ok = row["status"] == "complete"
            color = "ok" if ok else "warn"
            f.write(
                f"<tr><td><code>{escape(row['job'])}</code></td><td>{escape(row['methods'])}</td>"
                f"<td class='{color}'>{row['status'].capitalize()}</td><td>{row['valid']} / {row['expected']}</td>"
                f"<td>{'Yes' if row['shared'] and ok else ('No' if ok else '—')}</td>"
            )
            for col in ["median_ptm", "median_iptm", "median_ca_plddt", "clash_fraction"]:
                f.write(f"<td>{value(row.get(col))}</td>")
            f.write("</tr>")
        f.write("</tbody></table></div><nav>")
        for name in [
            "shared.fasta",
            "shared.tsv",
            "candidates.tsv",
            "samples.tsv",
            "origins.tsv",
            "recovery.tsv",
            "retry.txt",
        ]:
            f.write(f'<a href="{name}">{name}</a>')
        f.write("</nav>")
        _composition(f, stats.get("composition"))
        _biophysics(f, stats["biophysics"])
        f.write(
            "<h2>Interpretation</h2>"
            "<p><strong>Prediction confidence.</strong> The reported pTM, ipTM and Cα pLDDT values are the medians "
            "of the per-seed medians. Cα pLDDT is averaged over residues within each structure "
            "before aggregation. The clash fraction is the proportion of samples flagged by AlphaFold 3. "
            "A dash indicates an unavailable or inapplicable value.</p>"
            "<p><strong>Backbone recovery.</strong> For inputs with a reference structure, "
            '<a href="recovery.tsv">recovery.tsv</a> reports Cα RMSD (Å) after superposition '
            'for each sample. <a href="origins.tsv">origins.tsv</a> summarizes these deviations '
            "separately for each proposal and reference.</p>"
            "<p><strong>Scope.</strong> Method overlap describes agreement on sequence identity. "
            "Confidence scores and Cα RMSD characterize the predicted structures. "
            "Folding, binding and biological activity require experimental assessment.</p>"
            "</main></body></html>"
        )
