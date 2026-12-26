"""Offline view of pooled counts from a reference structure."""

from html import escape

_NAMES = {
    "A": ("丙氨酸", "Alanine"),
    "C": ("半胱氨酸", "Cysteine"),
    "D": ("天冬氨酸", "Aspartic acid"),
    "E": ("谷氨酸", "Glutamic acid"),
    "F": ("苯丙氨酸", "Phenylalanine"),
    "G": ("甘氨酸", "Glycine"),
    "H": ("组氨酸", "Histidine"),
    "I": ("异亮氨酸", "Isoleucine"),
    "K": ("赖氨酸", "Lysine"),
    "L": ("亮氨酸", "Leucine"),
    "M": ("甲硫氨酸", "Methionine"),
    "N": ("天冬酰胺", "Asparagine"),
    "P": ("脯氨酸", "Proline"),
    "Q": ("谷氨酰胺", "Glutamine"),
    "R": ("精氨酸", "Arginine"),
    "S": ("丝氨酸", "Serine"),
    "T": ("苏氨酸", "Threonine"),
    "V": ("缬氨酸", "Valine"),
    "W": ("色氨酸", "Tryptophan"),
    "Y": ("酪氨酸", "Tyrosine"),
}

_STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f2f5f3;color:#183b3a;font:15px/1.5 system-ui,sans-serif;
font-variant-numeric:tabular-nums}
main{max-width:1100px;margin:auto;padding:clamp(12px,3vw,36px)}
header,section{border-radius:18px;padding:clamp(16px,3vw,30px)}
header{background:linear-gradient(120deg,#102f36,#125951);color:white}
.brand{font-size:12px;letter-spacing:.15em;font-weight:700;color:#95e8c9}
h1{font-size:clamp(23px,3vw,33px);margin:9px 0 0;line-height:1.3}
p{margin:5px 0 0}
header p{color:#e0f1ee;overflow-wrap:anywhere}
dl{display:flex;gap:12px 36px;flex-wrap:wrap;margin:18px 0 0;border-top:1px solid #ffffff40;
padding-top:14px}
dt{font-size:13px;color:#bfdfd8}
dd{margin:0;font-size:21px;font-weight:650;overflow-wrap:anywhere}
dl div{min-width:0}
section{margin:16px 0;background:white;border:1px solid #dbe5e1}
.tables{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:32px}
table{border-collapse:collapse;width:100%;font-size:14px}
th,td{text-align:right;padding:8px 4px;border-bottom:1px solid #e7efec}
th:first-child{text-align:left}
thead th{color:#4c6966;font-size:13px;font-weight:600;padding-top:0}
tbody th{font-weight:500}
b{display:inline-block;background:#e5f4ef;color:#075e55;font:700 14px/25px monospace;
width:25px;text-align:center;border-radius:7px;margin-right:8px}
.bar{width:29%;padding-inline:10px}
.track,i{height:9px;display:block;border-radius:4px}
.track{background:#e9efee}
i{background:linear-gradient(90deg,#219987,#05625c)}
.na{background:repeating-linear-gradient(125deg,#eef1f0 0 4px,#cbd9d6 4px 6px)}
tbody tr:hover{background:#f5fbf9}
section p,footer{font-size:13px;color:#48635f}
section p{margin-top:16px}
footer{padding-inline:6px;overflow-wrap:anywhere}
code{font-size:12px}
@media(max-width:820px){.tables{grid-template-columns:1fr;gap:18px}}
@media(max-width:430px){.bar{width:17%;padding-inline:4px}table{font-size:13px}}
@media print{body{background:white}main{padding:0}header,.track,i{print-color-adjust:exact}
.tables{grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}tr{break-inside:avoid}}
"""


def render_reference(stats, lang):
    """Render existing summaries only. Both tables use the same visual scale."""

    def tr(zh, en):
        return zh if lang == "zh" else en

    def text(value):
        return "—" if value is None else escape(str(value))

    pool = stats["pooled"]
    fractions = pool["fractions"]
    peak = max((v for v in fractions.values() if v is not None), default=0)
    rows = []
    for code, names in _NAMES.items():
        share = fractions.get(code)
        percent = "—" if share is None else f"{share:.2%}"
        if share and percent == "0.00%":
            percent = "&lt;0.01%"
        width = 100 * share / peak if peak and share else 0
        pattern = " na" if share is None else ""
        rows.append(
            f'<tr><th scope="row"><b>{code}</b>{tr(*names)}</th>'
            f"<td>{text(pool['counts'].get(code))}</td>"
            f'<td class="bar" aria-hidden="true"><span class="track{pattern}">'
            f'<i style="width:{width:.4f}%"></i></span></td><td>{percent}</td></tr>'
        )

    def table(group):
        return (
            f'<table><thead><tr><th scope="col">{tr("氨基酸", "Amino acid")}</th>'
            f'<th scope="col">{tr("计数", "Count")}</th>'
            f'<th scope="col" colspan="2">{tr("占比", "Share")}</th></tr></thead>'
            f"<tbody>{''.join(group)}</tbody></table>"
        )

    chains = " · ".join(
        f"{text(chain)} {text(length)}" for chain, length in stats["chain_lengths"].items()
    )
    sources = "".join(
        f"<p>{text(name)} · SHA-256 <code>{text(digest)}</code></p>"
        for name, digest in stats["input_sha256"].items()
    )
    title = tr("参考结构的氨基酸组成", "Reference structure composition")
    note = tr(
        "条长按全表最高占比缩放。0 表示计数为零，— 表示数据不可用。",
        "Bars scale to the largest share across both columns. 0 means zero observed. — means unavailable.",
    )
    return f"""<!doctype html>
<html lang="{text(lang)}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · {text(stats["name"])}</title><style>{_STYLE}</style></head>
<body><main><header>
<div class="brand">DESIGNCHORD &nbsp; / &nbsp; REFERENCE</div>
<h1>{title}</h1>
<p>{text(stats["name"])} · {tr("仅汇总参考结构，不含模型候选。", "Reference only. No model candidates.")}</p>
<dl>
<div><dt>{tr("标准残基", "Standard residues")}</dt><dd>{text(pool["standard"])}</dd></div>
<div><dt>{tr("未知残基", "Unknown residues")}</dt><dd>{text(pool["unknown"])}</dd></div>
<div><dt>{tr("链与长度", "Chain lengths")}</dt><dd>{chains or "—"}</dd></div>
</dl></header>
<section><div class="tables">{table(rows[:10])}{table(rows[10:])}</div>
<p>{note}</p></section><footer>{sources}</footer>
</main></body></html>"""
