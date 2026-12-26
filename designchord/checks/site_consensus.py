"""Offline site agreement audit for anonymous coverage histograms."""

import csv
import hashlib
import io

from designchord.io import check, save, table, writing

HEADER = ("reporting", "sites", "unanimous", "discordant")
BINS = {
    "confirmed": ("Full agreement", "#007366"),
    "discordant": ("Disagreement", "#a74028"),
    "partial": ("Partial agreement", "#4266a4"),
    "unresolved": ("Unresolved", "#977019"),
    "insufficient": ("Under two reports", "#647083"),
}


def parse(raw, methods):
    """One row per coverage level, with no inferred calls for missing methods."""
    check(type(methods) is int and methods >= 2, "Panel size must be at least two")
    rows = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), delimiter="\t", strict=True)
    check(tuple(next(rows, ())) == HEADER, f"Expected columns {', '.join(HEADER)}")
    grouped = {}
    for n, row in enumerate(rows, 2):
        check(
            len(row) == len(HEADER) and all(x.isascii() and x.isdecimal() for x in row),
            f"Expected four nonnegative integer counts at line {n}",
        )
        reporting, sites, unanimous, discordant = map(int, row)
        check(reporting <= methods, f"Coverage exceeds panel size at line {n}")
        check(reporting not in grouped, f"Duplicate coverage level at line {n}")
        check(unanimous + discordant <= sites, f"Counts exceed sites at line {n}")
        check(reporting >= 2 or not (unanimous or discordant), f"Need two reports at line {n}")
        grouped[reporting] = dict(
            reporting=reporting,
            sites=sites,
            confirmed=unanimous if reporting == methods else 0,
            discordant=discordant,
            partial=unanimous if reporting < methods else 0,
            unresolved=sites - unanimous - discordant if reporting >= 2 else 0,
            insufficient=sites if reporting < 2 else 0,
        )
    check(any(r["sites"] for r in grouped.values()), "The archive contains no sites")
    return [grouped[k] for k in sorted(grouped, reverse=True)]


def summarize(rows, methods):
    sites = sum(row["sites"] for row in rows)
    counts = {key: sum(row[key] for row in rows) for key in BINS}
    complete = next((r for r in rows if r["reporting"] == methods), None)
    resolved = complete["confirmed"] + complete["discordant"] if complete else 0
    yes = counts["confirmed"]
    # Disagreement persists even if the unreported methods later supply calls.
    possible = sites - counts["discordant"]
    return dict(
        methods=methods,
        sites=sites,
        counts=counts,
        unknown=possible - yes,
        fully_reported=complete["sites"] if complete else 0,
        fully_resolved=resolved,
        complete_case_rate=yes / resolved if resolved else None,
        lower_bound=yes / sites,
        upper_bound=possible / sites,
    )


def report(source, out, methods, *, synthetic=False):
    raw = source.read_bytes()
    rows = parse(raw, methods)
    stats = summarize(rows, methods)
    stats.update(
        source="SYNTHETIC" if synthetic else "ARCHIVE",
        input_sha256=hashlib.sha256(raw).hexdigest(),
    )
    out.mkdir(parents=True, exist_ok=False)
    save(out / "summary.json", stats)
    table(out / "coverage.tsv", "reporting sites " + " ".join(BINS), rows)
    with writing(out / "index.html") as f:
        f.write(render(stats, rows))
    return stats


def bar(counts, total):
    if not total:
        return "—"
    parts = "".join(
        f'<span style="width:{counts[k] / total:.8%};background:{color}" '
        f'title="{name} · {counts[k]:,}"></span>'
        for k, (name, color) in BINS.items()
        if counts[k]
    )
    return f'<div class="bar" aria-hidden="true">{parts}</div>'


def render(stats, rows):
    n, m, counts = stats["sites"], stats["methods"], stats["counts"]
    rate = stats["complete_case_rate"]
    estimate = "Not estimable" if rate is None else f"{rate:.1%}"
    interval = f"{stats['lower_bound']:.1%} – {stats['upper_bound']:.1%}"
    legend = "".join(
        f'<li><i style="background:{color}"></i>{name}<b>{counts[k]:,}</b>'
        f"<small>{counts[k] / n:.1%}</small></li>"
        for k, (name, color) in BINS.items()
    )
    headings = "".join(f'<th scope="col">{name}</th>' for name, _ in BINS.values())
    body = ""
    for row in rows:
        cells = "".join(f'<td data-label="{name}">{row[k]:,}</td>' for k, (name, _) in BINS.items())
        body += (
            f'<tr><th scope="row">{row["reporting"]} / {m}</th><td data-label="Sites">{row["sites"]:,}</td>'
            f"<td>{bar(row, row['sites'])}</td>{cells}</tr>"
        )
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Site consensus · DesignChord</title>
<style>
*{{box-sizing:border-box}}
body{{margin:0;background:#f3f6f9;color:#142b43;font:16px/1.5 system-ui;font-variant-numeric:tabular-nums}}
main{{max-width:1040px;margin:auto;padding:clamp(16px,4vw,48px)}}
header{{color:#00665d;font-size:13px;font-weight:700;letter-spacing:.1em}}
h1,h2,p{{margin:0 0 12px}}h1{{font-size:34px}}h2{{font-size:19px}}
section{{margin-top:18px;background:white;border:1px solid #dce4eb;border-radius:14px;padding:22px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:20px}}
strong{{display:block;font-size:26px}}p,small,footer{{color:#455c72}}
.bar{{display:flex;overflow:hidden;border-radius:4px;height:23px;print-color-adjust:exact}}
ul{{list-style:none;margin:16px 0;padding:0}}li{{display:flex;align-items:center;gap:10px;padding:3px 0}}
i{{width:12px;height:12px;border-radius:3px}}b{{margin-left:auto}}small{{width:56px;text-align:right}}
.scroll{{overflow:auto}}table{{border-collapse:collapse;width:100%;font-size:14px;text-align:right}}
th,td{{padding:10px 7px;border-bottom:1px solid #dce4eb}}td .bar{{min-width:105px;height:12px}}
th:first-child{{text-align:left}}footer{{font-size:13px;padding:18px 0;overflow-wrap:anywhere}}
@media (max-width:800px){{
  thead{{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}}
  table,tbody,tr{{display:block}}tr+tr{{border-top:1px solid #dce4eb;margin-top:12px;padding-top:12px}}
  th,td{{display:block;border:0;padding:3px 0}}
  th::before{{content:"Reporting "}}td[data-label]::before{{content:attr(data-label);float:left}}
  td .bar{{height:9px;margin:4px 0 6px}}
  section{{padding:16px}}li{{gap:6px}}small{{width:50px}}.grid{{grid-template-columns:1fr}}
}}
</style>
<main><header>DESIGNCHORD &nbsp; / &nbsp; {stats["source"]}</header>
<h1>Site consensus</h1>
<p>{n:,} registered sites · {m:,} methods in the planned panel · {stats["fully_reported"]:,} sites with full coverage</p>
<section class="grid">
<div>Full-panel agreement bounds<strong>{interval}</strong>Across all {n:,} sites</div>
<div>Complete-case agreement<strong>{estimate}</strong>{counts["confirmed"]:,} of {stats["fully_resolved"]:,} resolved, fully reported sites</div>
<div>Unknown full-panel status<strong>{stats["unknown"]:,}</strong>Partial, unresolved or fewer than two reports</div>
</section>
<section><h2>Evidence across all sites</h2>{bar(counts, n)}<ul>{legend}</ul>
<p>Full agreement requires all methods. A confirmed disagreement rules it out even if some methods are missing.
Partial agreement means all reporting methods agree and others are missing.</p>
<p>Unresolved sites have at least two reports without a definitive result.
The bounds allow all unknown sites to disagree or agree. They describe missing information, without a probability model.</p></section>
<section><h2>Coverage breakdown</h2><div class="scroll" tabindex="0" role="region" aria-label="Coverage counts">
<table><thead><tr><th scope="col">Reporting</th><th scope="col">Sites</th>
<th scope="col">Distribution</th>{headings}</tr></thead><tbody>{body}</tbody></table></div></section>
<footer>Agreement alone does not establish accuracy or method independence.<br>
Input SHA-256 &nbsp; {stats["input_sha256"]}</footer></main></html>
"""
