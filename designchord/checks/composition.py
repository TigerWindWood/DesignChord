"""Descriptive residue totals for archived proposals or a reference structure."""

import csv
from collections import Counter, defaultdict
from html import escape

from designchord.io import check, digest, read_json, save, slug, table, writing

CODES = "ACDEFGHIKLMNPQRSTVWY"


def records(path, required):
    delimiter = "," if path.suffix.lower() == ".csv" else "\t"
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=delimiter, strict=True)
        columns = reader.fieldnames or []
        check(
            set(required) <= set(columns) and len(columns) == len(set(columns)),
            f"{path.name} requires distinct columns including {', '.join(required)}",
        )
        for i, row in enumerate(reader, 2):
            check(None not in row and None not in row.values(), f"{path.name}: invalid row {i}")
            yield row


def totals(strings):
    counts = Counter()
    for text in strings:
        value = "".join(text.split()).upper()
        check(value and not set(value).difference(CODES + "X"), "Empty or invalid archive record")
        counts.update(value)
    return counts


def archive_entries(source):
    if source.is_file():
        check(source.suffix.lower() in (".tsv", ".csv"), "Supply a proposal TSV or CSV")
        for row in records(source, ["method", "sequence"]):
            yield row["method"], totals([row["sequence"]]), "imported"
        return
    # support is deduplicated. Preserve the original proposal multiplicity in origins.
    jobs = {}
    for row in records(source / "support.tsv", ["job", "sequences"]):
        job = row["job"]
        check(job and job not in jobs, "Missing or duplicate support job")
        chains = {}
        for field in row["sequences"].split("|"):
            key, _, value = field.partition("=")
            check(key and key not in chains and value, "Malformed chain field in support.tsv")
            chains[key] = value
        jobs[job] = totals(chains.values())
    for row in records(source / "origins.tsv", ["job", "method"]):
        check(row["job"] in jobs, "Origin missing from support.tsv")
        yield row["method"], jobs[row["job"]], row.get("kind")


def composition(counts):
    known = sum(counts[k] for k in CODES)
    return dict(
        standard=known,
        unknown=counts["X"],
        counts={a: counts[a] for a in CODES},
        fractions={a: counts[a] / known if known else None for a in CODES},
    )


def summarize(counts, lengths):
    return dict(
        proposals=sum(lengths.values()),
        min_length=min(lengths),
        max_length=max(lengths),
        equal_lengths=len(lengths) == 1,
        lengths={str(n): lengths[n] for n in sorted(lengths)},
        **composition(counts),
    )


def reference_summary(source, hashes):
    from designchord.structure import chains

    lengths = {}
    counts = Counter()
    for name, (observed, _, _) in chains(source).items():
        lengths[name] = len(observed)
        counts.update(code if code in CODES else "X" for code in observed)
    check(digest(source) == hashes[source.name], "Structure changed during analysis")
    return dict(
        source="REFERENCE",
        name=source.name,
        input_sha256=hashes,
        chain_lengths=lengths,
        pooled=composition(counts),
    )


def analyze(source, synthetic=False, *, generated_only=False, demo=False):
    files = [source / "origins.tsv", source / "support.tsv"] if source.is_dir() else [source]
    hashes = {f.name: digest(f) for f in files}
    if source.is_file() and source.name.endswith((".pdb", ".cif", ".mmcif", ".cif.zst")):
        check(not synthetic, "--synthetic applies to proposal archives only")
        return reference_summary(source, hashes)
    if source.is_dir() and (source / "plan.json").is_file():
        synthetic = synthetic or read_json(source / "plan.json").get("demo", False)
    amounts, lengths = defaultdict(Counter), defaultdict(Counter)
    unlabeled = excluded = 0
    for method, counts, kind in archive_entries(source):
        if generated_only and kind != "generated" and not (demo and kind in ("imported", None)):
            excluded += 1
            continue
        if not method.strip():
            unlabeled += 1
            continue
        name = slug(method.strip().lower(), "method")
        amounts[name].update(counts)
        lengths[name][sum(counts.values())] += 1
    if generated_only and not amounts:
        return dict(
            status="unavailable",
            reason="No labelled generated proposals with recorded provenance",
            excluded_other=excluded,
            excluded_unlabelled=unlabeled,
        )
    check(amounts, "No method-labelled proposals in this archive")
    check(hashes == {f.name: digest(f) for f in files}, "Archive changed during analysis")
    return dict(
        source="SYNTHETIC" if synthetic else "ARCHIVE",
        input_sha256=hashes,
        excluded_unlabelled=unlabeled,
        excluded_other=excluded,
        scope="generated" if generated_only else "archive",
        methods={k: summarize(amounts[k], lengths[k]) for k in sorted(amounts)},
        pooled=summarize(sum(amounts.values(), Counter()), sum(lengths.values(), Counter())),
    )


def groups(stats):
    if stats["source"] == "REFERENCE":
        yield "reference", "", stats["pooled"]
        return
    for name, values in stats["methods"].items():
        yield "method", name, values
    yield "pooled", "", stats["pooled"]


def report(source, out, *, lang="en", synthetic=False):
    stats = analyze(source, synthetic)
    return write_report(stats, out, lang=lang)


def generated_report(source, out, *, synthetic, demo, expected):
    """Write only descriptive totals. Read preselection provenance, never structure samples."""
    check(source.is_dir(), "Expected a run archive")
    if not all((source / name).is_file() for name in ("origins.tsv", "support.tsv")):
        return dict(status="unavailable", reason="Missing proposal archive tables")
    stats = analyze(source, synthetic, generated_only=True, demo=demo)
    if stats.get("status") == "unavailable":
        return stats
    pool = stats["pooled"]
    check(
        pool["proposals"] + stats["excluded_unlabelled"] + stats["excluded_other"] == expected,
        "Composition archive count differs from the run record",
    )
    check(not out.is_symlink(), "Refusing to update a symlinked composition directory")
    if out.exists() and any(out.iterdir()):
        summary = out / "summary.json"
        check(
            summary.is_file() and read_json(summary).get("scope") == "generated",
            "A different report already occupies the composition directory",
        )
    write_report(stats, out, lang="en", embedded=True)
    return dict(
        status="available",
        source=stats["source"],
        methods=len(stats["methods"]),
        excluded_unlabelled=stats["excluded_unlabelled"],
        excluded_other=stats["excluded_other"],
        **{k: pool[k] for k in ("proposals", "standard", "unknown", "equal_lengths")},
    )


def write_report(stats, out, *, lang, embedded=False):
    if stats["source"] == "REFERENCE":
        from .composition_reference import render_reference

        html = render_reference(stats, lang)
    else:
        html = render(stats, lang)
    out.mkdir(parents=True, exist_ok=embedded)
    save(out / "summary.json", stats)
    table(
        out / "composition.tsv",
        "source scope method amino_acid count standard unknown fraction",
        (
            dict(
                source=stats["source"],
                scope=scope,
                method=method,
                amino_acid=aa,
                count=s["counts"][aa],
                standard=s["standard"],
                unknown=s["unknown"],
                fraction=s["fractions"][aa],
            )
            for scope, method, s in groups(stats)
            for aa in CODES
        ),
    )
    if stats["source"] == "REFERENCE":
        table(
            out / "lengths.tsv",
            "source scope chain length",
            (
                dict(source=stats["source"], scope="reference", chain=k, length=n)
                for k, n in stats["chain_lengths"].items()
            ),
        )
    else:
        table(
            out / "lengths.tsv",
            "source scope method length proposals",
            (
                dict(source=stats["source"], scope=scope, method=method, length=n, proposals=num)
                for scope, method, s in groups(stats)
                for n, num in s["lengths"].items()
            ),
        )
    if embedded:
        with writing(out / "zh.html") as f:
            f.write(render(stats, "zh"))
    with writing(out / "index.html") as f:
        f.write(html)
    return stats


def render(stats, lang):
    def tr(en, zh):
        return zh if lang == "zh" else en

    items = [
        (escape(name) if name else tr("Pooled", "合计"), row) for _, name, row in groups(stats)
    ]
    heading = tr("Amino acid composition", "氨基酸组成与候选长度")
    note = ""
    if stats.get("scope") == "generated":
        heading = tr("Generated sequence composition", "生成序列的氨基酸频率")
        note = tr(
            "Generated records only. References and repeated structure samples are excluded. Other records excluded",
            "只统计生成序列。参考结构和重复结构样本不参与计数。排除其他来源记录数",
        )
        note = f"<p>{note} · {stats['excluded_other']}</p>"
    pooled = stats["pooled"]
    source = (
        tr("Synthetic example", "模拟示例")
        if stats["source"] == "SYNTHETIC"
        else tr("Archive", "归档数据")
    )

    def cell(s, aa):
        v = s["fractions"][aa]
        if v is None:
            return "<td>—</td>"
        label = "&lt;0.01%" if 0 < v < 0.0001 else f"{v:.2%}"
        return f'<td style="background:rgba(13,143,130,{0.65 * v / peak:.4f})">{label}<small>{s["counts"][aa]:,}</small></td>'

    peak = max((x or 0 for _, row in items for x in row["fractions"].values()), default=0)
    names = "".join(f'<th scope="col">{name}</th>' for name, _ in items)
    heatmap = "".join(
        f'<tr><th scope="row">{aa}</th>' + "".join(cell(s, aa) for _, s in items) + "</tr>"
        for aa in CODES
    )
    body = ""
    for name, s in items:
        span = (
            f"{s['min_length']:,}"
            if s["equal_lengths"]
            else f"{s['min_length']:,}–{s['max_length']:,}"
        )
        body += f'<tr><th scope="row">{name}</th><td>{s["proposals"]:,}</td><td>{span}</td><td>{s["standard"]:,}</td><td>{s["unknown"]:,}</td></tr>'
    verdict = (
        tr("All proposals have the same length.", "全部候选等长。")
        if pooled["equal_lengths"]
        else tr("Lengths vary across proposals.", "候选长度不完全相同。")
    )
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>DesignChord · {heading}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#f2f6f7;color:#133040;font:15px/1.55 system-ui,sans-serif;font-variant-numeric:tabular-nums}}
main{{max-width:1000px;margin:auto;padding:clamp(12px,3vw,30px)}}header{{font-size:13px;letter-spacing:.08em;color:#006258;font-weight:700}}
h1{{margin:9px 0;font-size:clamp(23px,4vw,34px)}}h2{{font-size:17px;margin:0 0 10px}}
section{{padding:15px;background:white;border-radius:14px;border:1px solid #d9e5e7;margin:14px 0}}
.scroll{{overflow:auto}}table{{width:100%;border-spacing:3px;white-space:nowrap;font-size:14px}}
th,td{{text-align:center;padding:5px 10px;border-radius:4px}}th{{background:#f0f5f6}}th:first-child{{position:sticky;left:0}}
small{{display:block;font-size:12px}}p,footer{{font-size:13px;color:#455e70;margin:8px 0}}
label{{cursor:pointer;font-size:14px}}input{{accent-color:#016b62}}#show:not(:checked)~.scroll small{{display:none}}
@media(max-width:520px){{section{{padding:10px}}th,td{{font-size:12px;padding:6px}}}}
@media print{{body{{background:white}}*{{print-color-adjust:exact}}td,th{{padding:1px}}}}
</style></head><body><main><header>DESIGNCHORD　/　{source}</header><h1>{heading}</h1>{note}
<section><h2>{verdict}</h2><div class="scroll"><table><thead><tr>
<th>{tr("Source", "来源")}</th><th>{tr("Proposals", "候选条数")}</th>
<th>{tr("Length", "长度")}</th><th>{tr("Standard residues", "标准残基数")}</th><th>X</th>
</tr></thead><tbody>{body}</tbody></table></div>
<p>{tr("All labelled proposals count, including repeats. Chain lengths are summed per proposal. Unlabelled records excluded", "每条有来源的记录计一次，保留重复。多链记录的长度为各链长度之和。已排除无标签记录")} · {stats["excluded_unlabelled"]}</p></section>
<section><h2>{tr("Frequency by source", "各来源的整批氨基酸频率")}</h2>
<p>{tr("Each column uses its total standard residue count. X counts toward length only. The shared color scale goes from zero to the highest frequency. A dash means no standard residues.", "各列分母为该列标准氨基酸总数。X 只计入长度。颜色按全表统一比例从浅到深，破折号表示没有标准氨基酸。")}</p>
<input type="checkbox" id="show"><label for="show">{tr("Show counts", "显示计数")}</label>
<div class="scroll"><table><thead><tr><th>{tr("Class", "类别")}</th>{names}</tr></thead>
<tbody>{heatmap}</tbody></table></div></section>
<footer>{tr("Counts and length distributions", "计数和长度分布")} · composition.tsv · lengths.tsv · summary.json</footer></main></body></html>"""
