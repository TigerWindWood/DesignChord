"""Self-contained HTML view of reported agreement estimates."""

import math
from html import escape

STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f2f6f7;color:#162d40;font:15px/1.55 system-ui,sans-serif;
 font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
main{max-width:990px;margin:auto;padding:clamp(14px,4vw,40px)}
header{color:#00685d;font-weight:650;letter-spacing:.08em;font-size:13px}
h1{font-size:clamp(25px,4vw,34px);margin:12px 0 4px;line-height:1.3}
h2{font-size:17px;margin:0 0 10px}
section{background:white;border:1px solid #dce6e8;border-radius:16px;margin:18px 0;padding:clamp(16px,3vw,27px)}
p,small,footer{color:#466075}p{margin:6px 0}small,footer{font-size:13px}
input{accent-color:#007569;width:17px;height:17px;margin:0 6px 0 0;vertical-align:middle}
label{display:inline-block;cursor:pointer;padding:10px 16px 10px 0;font-size:14px}
#sd:not(:checked) ~ .plot .spread,#ref:not(:checked) ~ .plot .reference{display:none}
.within{--color:#007767}.between{--color:#365eae}.reference{--color:#ac5114}
.group{border-top:1px solid #dfebed;padding-top:15px;margin-top:14px}
.group h2{color:var(--color)}a{color:#235798}
.line,.axis{display:grid;grid-template-columns:31% 1fr 120px;align-items:center;gap:14px;margin:13px 0}
.name{font-size:14px}.value{text-align:right;font-size:17px;font-weight:650}
.value small{font-weight:400}.track{height:16px;position:relative}
.track:before{content:"";position:absolute;top:5px;width:100%;height:6px;background:#e6eef0;border-radius:3px}
.zero{position:absolute;top:-2px;height:20px;width:1px;background:#80969f;left:var(--origin)}
.track .spread{position:absolute;height:2px;top:7px;background:var(--color);left:var(--low);width:var(--length)}
.track .spread:before,.track .spread:after{content:"";position:absolute;top:-4px;height:10px;width:2px;background:inherit}
.track .spread:after{right:0}
.dot{position:absolute;left:var(--pos);top:2px;background:var(--color);border-radius:50%;width:12px;height:12px;transform:translateX(-50%)}
.ticks{grid-column:2;position:relative;height:18px}
.ticks span{position:absolute;transform:translateX(-50%);color:#496376;font-size:12px}
table{width:100%;border-collapse:collapse;table-layout:fixed}
th,td{text-align:left;padding:10px 5px;border-bottom:1px solid #e1e8ec;font-size:14px}
th:first-child{width:56%}th+th,td+td{text-align:right}
.scroll{overflow:auto;margin:12px 0}
.matrix{table-layout:auto;border-spacing:4px;border-collapse:separate}
.matrix :is(td,th){font-weight:550;text-align:center;border:0;width:auto;padding:9px 4px;
 border-radius:6px;min-width:4em;max-width:10em}
.matrix td{white-space:nowrap}
.matrix .self{box-shadow:inset 0 0 0 2px #456074}
.matrix .absent{background:repeating-linear-gradient(135deg,#f4f7f9 0 4px,#e3e9ee 4px 6px)}
.note{padding:12px 15px;background:#eaf5f3;border-radius:8px;margin-top:14px;color:#1e4c4a}
@media(max-width:670px){
.line,.axis{grid-template-columns:1fr auto;gap:5px 10px;margin:16px 0}
.track{grid-column:1/-1;grid-row:2}.ticks{grid-column:1/-1}.name{font-size:13px}
.value{font-size:16px}th,td{font-size:13px}th:first-child{width:47%}
.matrix{border-spacing:2px}.matrix :is(td,th){padding:9px 2px;min-width:3.35em}
.matrix th:first-child{min-width:1em;width:auto}
}
@media print{body{background:white}section,.line,tr{break-inside:avoid}input,label{display:none}
*{print-color-adjust:exact}}
"""


def number(value):
    """Preserve small nonzero estimates without rendering them as zero."""
    return f"{value:.2f}" if value == round(value, 2) else f"{value:.6g}"


def signed(value):
    return ("+" if value > 0 else "") + number(value)


def matrix(records):
    """Show small panels in input order without filling in unreported pairs."""
    ids = [r["left"] for r in records if r["kind"] == "within"]
    if not 3 <= len(ids) <= 20:
        return ""
    values = {}
    for r in records:
        if r["kind"] == "reference":
            continue
        a, b = r["left"], r["right"] or r["left"]
        values[a, b] = values[b, a] = r["mean_kappa"]

    def cell(left, right):
        value = values.get((left, right))
        if value is None:
            return '<td class="absent">—</td>'
        rgb = "197,74,31" if value < 0 else "0,137,126"
        kind = "self" if left == right else "pair"
        return (
            f'<td class="{kind}" style="background:rgba({rgb},{abs(value) * 0.44:.4f})">'
            f"{number(value)}</td>"
        )

    columns = "".join(f'<th scope="col">{escape(m)}</th>' for m in ids)
    rows = "".join(
        f'<tr><th scope="row">{escape(m)}</th>' + "".join(cell(m, n) for n in ids) + "</tr>"
        for m in ids
    )
    title = "Agreement matrix · mean κ"
    return f"""<section><h2>{title}</h2>
<p>The outlined diagonal shows repeated runs of each model. Off-diagonal cells compare models. A dash means no comparison was reported.</p>
<div class="scroll" tabindex="0" role="region" aria-label="{title}">
<table class="matrix"><thead><tr><th>κ</th>{columns}</tr></thead><tbody>{rows}</tbody></table>
</div><small>Green indicates agreement above chance, orange below chance. White marks zero.</small></section>"""


def render(stats):
    groups = {
        "within": "Within models · repeated runs",
        "between": "Between models · same items",
        "reference": "Agreement with a reference",
    }
    records = stats["comparisons"]
    # Keep all whiskers visible, including those that extend past ±1.
    low = min(0, math.floor(min(r["mean_kappa"] - (r["sd"] or 0) for r in records)))
    high = max(1, math.ceil(max(r["mean_kappa"] + (r["sd"] or 0) for r in records)))
    width = high - low

    def pct(value):
        return f"{(value - low) / width:.6%}"

    def line(r):
        mean, sd = r["mean_kappa"], r["sd"]
        names = escape(r["left"])
        if r["right"]:
            names += " ↔ " + escape(r["right"])
        whisker = ""
        spread = "SD missing"
        if sd is not None:
            spread = f"± {number(sd)}"
            if sd:
                whisker = (
                    f'<i class="spread" style="--low:{pct(mean - sd)};'
                    f'--length:{2 * sd / width:.6%}"></i>'
                )
        return (
            f'<div class="line"><div class="name">{names}</div>'
            f'<div class="track" aria-hidden="true"><i class="zero"></i>{whisker}'
            f'<i class="dot" style="--pos:{pct(mean)}"></i></div>'
            f'<div class="value">{number(mean)} <small class="spread">{spread}</small></div></div>'
        )

    plot = ""
    ref_toggle = ""
    for kind, label in groups.items():
        lines = "".join(line(r) for r in records if r["kind"] == kind)
        if not lines:
            continue
        if kind == "reference":
            ref_toggle = (
                '<input type="checkbox" id="ref" checked><label for="ref">Show reference</label>'
            )
        plot += f'<div class="group {kind}"><h2>{label}</h2>{lines}</div>'

    ticks = [i / 4 for i in range(5)] if width == 1 else range(low, high + 1)
    axis = "".join(f'<span style="left:{pct(v)}">{v:g}</span>' for v in ticks)
    rows = "".join(
        f"<tr><td>{escape(r['left'])} ↔ {escape(r['right'])}</td>"
        f"<td>{signed(r['left_gap'])}</td><td>{signed(r['right_gap'])}</td></tr>"
        for r in stats["contrasts"]
    )
    study = stats["study"]
    context = "Archived study summaries"
    source = ""
    if stats["source"] == "SYNTHETIC":
        context = "Synthetic example · Fictional values for testing the charts"
    elif study:
        n, repeats = study["questions"], study["repetitions"]
        context = (
            f"Published question-answering study · {n} questions, {repeats} rounds · Simple prompts"
        )
        doi = study["doi"]
        source = (
            f'<p>{study["citation"]} · <a href="https://doi.org/{doi}">DOI {doi}</a></p>'
            f"<p>{study['statistic']}</p>"
            "<p>The two configurations used different platforms. The model-generated "
            "reference answers provide no independent validation.</p>"
        )
    title = "Consensus and uncertainty"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · DesignChord</title><style>{STYLE}</style></head>
<body><main>
<header>DESIGNCHORD &nbsp; / &nbsp; {stats["source"]}</header>
<h1>{title}</h1><p>{context}</p>
<small>{stats["models"]} models ·
{len(stats["contrasts"])}/{stats["possible_pairs"]} pairs reported ·
{stats["missing_sd"]} missing SDs</small>
{matrix(records)}
<section><h2>Reported agreement · κ</h2>
<input type="checkbox" id="sd" checked><label for="sd">Show standard deviations</label>
{ref_toggle}
<div class="plot" style="--origin:{pct(0)}">{plot}
<div class="axis"><div class="ticks">{axis}</div></div></div>
<small>Dots mark means. Whiskers show one reported standard deviation on either side. They are not confidence intervals.</small>
<p class="note">κ equals 1 for perfect agreement and 0 for chance-level agreement. Agreement alone does not establish accuracy.</p>
</section>
<section><h2>Within-model κ minus between-model κ</h2>
<p>Each column subtracts the pair’s κ from one model’s repeat κ. A positive difference means more agreement on repeats. Differences can range from −2 to 2.</p>
<table><thead><tr><th scope="col">Left ↔ Right</th>
<th scope="col">Left Δκ</th><th scope="col">Right Δκ</th>
</tr></thead><tbody>{rows}</tbody></table>
<small>Descriptive differences only. The reported SDs do not establish the uncertainty of paired differences.</small></section>
<footer>{source}<p>SHA-256 · {stats["input_sha256"]}</p></footer>
</main></body></html>"""
