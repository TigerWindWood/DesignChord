"""Standalone run report with no third-party assets, scripts or network access."""

from html import escape

from .io import writing


def render(dest, rows, stats, plan):
    def value(x):
        return "—" if x is None else f"{x:.3f}"

    demo = stats["synthetic"]
    with writing(dest / "index.html") as f:
        f.write("""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>DesignChord · Run report</title><style>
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
                "<aside>Synthetic demo data present. Do not use these values as scientific results.</aside>"
            )
        f.write("<h1>AlphaFold 3 validation</h1>")
        if not rows:
            f.write(
                "<aside>No inputs met the method threshold. No predictions were requested.</aside>"
            )
        f.write(
            f"<p>Shared candidates have complete sample coverage and at least {plan['min_methods']} "
            "distinct proposal methods. Each method counts once per input.</p><section>"
        )
        for label, v in [
            ("Proposals", plan["proposals"]),
            ("Planned inputs", f"{stats['jobs']} / {plan['distinct_inputs']}"),
            ("Valid samples", f"{stats['samples_valid']} / {stats['samples_expected']}"),
            ("Complete inputs", stats["complete"]),
            ("Shared candidates", stats["shared"]),
        ]:
            f.write(f"<article>{label}<b>{v}</b></article>")
        f.write('</section><div class="sheet"><table><thead><tr>')
        for col in [
            "Job",
            "Methods",
            "Status",
            "Samples",
            "Shared",
            "pTM",
            "ipTM",
            "CA pLDDT",
            "Clashes",
        ]:
            f.write(f"<th>{col}</th>")
        f.write("</tr></thead><tbody>")
        for row in rows:
            ok = row["status"] == "complete"
            color = "ok" if ok else "warn"
            f.write(
                f"<tr><td><code>{escape(row['job'])}</code></td><td>{escape(row['methods'])}</td>"
                f"<td class='{color}'>{row['status']}</td><td>{row['valid']} / {row['expected']}</td>"
                f"<td>{'yes' if row['shared'] and ok else '—'}</td>"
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
        f.write(
            "</nav><p>Scores are medians of per-seed medians. Clashes are the fraction of "
            "samples flagged by AF3. A dash denotes a missing or inapplicable value.</p>"
            "<p>Method agreement and confidence do not establish binding or biological function.</p>"
            "</main></body></html>"
        )
