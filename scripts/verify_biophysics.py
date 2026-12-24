"""Verify two experimental cohorts and a published soluble expression benchmark."""

import argparse
import csv
import hashlib
import io
import statistics
import zipfile
from collections import Counter
from pathlib import Path

from designchord.biophysics import COLUMNS
from designchord.evidence_report import archive
from designchord.io import check, save, table

DESIGNS_SHA = "68a6bf76dd0ea6387e597bbd4de234d4b9fc7bc2162c569e12187f2158df5d48"
ANTIBODIES_SHA = "50b30189c27edadba0846784db25d61232d14d569436c11f0a77133223d8807d"
SUPPLEMENT = "Supplementary information/Suppl_Table_1__.xlsx"
EXPRESSION = Path(__file__).resolve().parents[1] / "examples/verification/biophysics/expression.tsv"
EXPRESSION_SHA = "0a1e76689d72a4f325146077a41ca71b07a1f1cfdd0f43dd891e516009be15b2"


# These digests cover the anonymous registries and their observation tables.
COHORTS = {
    "designs": (
        "1a3f1d9887240a6bb8f2bf3cd3054fc895c90d273febb9b8b3fa79fd92d1cadc",
        "0e08764d8cde57816d11cbd6ecf299d13a9e1e917090641007ef6e96f4a7064d",
        614,
        967,
    ),
    "antibodies": (
        "06163daaee0c7ba8e5c3bfc026bb199a4fa5495f5cde64dcb05c67da8b73c8a3",
        "75c26353f3665e48a8d7036d23c5ae056d9d03c90d35b129ffc110c261a74cc4",
        152,
        302,
    ),
}


def pinned(path, expected):
    data = path.read_bytes()
    check(hashlib.sha256(data).hexdigest() == expected, f"Unexpected revision of {path.name}")
    return data


def observation(job, prop, value, unit, context, source):
    return dict(
        job=job,
        property=prop,
        evidence="measured",
        value=value,
        unit=unit,
        context=context,
        source=source,
        replicate="1",
    )


def expression():
    """Every confusion matrix refers to the same balanced cohort."""
    source = pinned(EXPRESSION, EXPRESSION_SHA)
    rows = list(csv.DictReader(io.StringIO(source.decode()), delimiter="\t"))
    check([int(r["row"]) for r in rows] == list(range(1, 13)), "Incomplete reference table")
    for row in rows:
        tp, tn, fp, fn = [int(row[k]) for k in ("tp", "tn", "fp", "fn")]
        check(min(tp, tn, fp, fn) >= 0 and tp + fn == tn + fp == 1550, "Invalid denominators")
        accuracy = 100 * (tp + tn) / (tp + tn + fp + fn)
        check(abs(accuracy - float(row["accuracy_percent"])) <= 0.05, "Accuracy discrepancy")
    return dict(shared_test_set=3100, reference_rows=len(rows), discrepancies=0)


def sensitivity(by_study):
    """Distinguish positive records among all inputs from positivity among recorded outcomes."""
    total = sum(by_study.values(), Counter())
    check(set(total) <= {"TRUE", "FALSE", ""}, "Unexpected binary outcome")
    positive = total["TRUE"]
    observed = positive + total["FALSE"]
    check(observed > 0, "No observed outcomes")
    rates, omissions = [], []
    for counts in by_study.values():
        n = counts["TRUE"] + counts["FALSE"]
        if n:
            rates.append(counts["TRUE"] / n)
        if observed > n:
            omissions.append((positive - counts["TRUE"]) / (observed - n))
    return dict(
        registered=sum(total.values()),
        observed=observed,
        positive=positive,
        missing=total[""],
        documented_positive_fraction=positive / sum(total.values()),
        observed_positive_fraction=positive / observed,
        studies_with_data=len(rates),
        unweighted_study_mean=statistics.mean(rates),
        leave_one_study_out_range=[min(omissions), max(omissions)] if len(rates) > 1 else None,
    )


def designs(path):
    data = pinned(path, DESIGNS_SHA)
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    registry, records, studies, joint = [], [], Counter(), Counter()
    counts = {key: {} for key in ("Expressed", "Soluble", "Monomeric", "Experimental Success")}
    for i, row in enumerate(reader, 1):
        job = f"D{i:03d}"
        registry.append(dict(job=job))
        studies[row["article"]] += 1
        for key, groups in counts.items():
            groups.setdefault(row["article"], Counter())[row[key]] += 1
        joint[row["Expressed"], row["Soluble"]] += 1
        for column, prop in (("Soluble", "solubility"), ("Monomeric", "oligomeric_state")):
            if row[column] == "":
                continue
            check(row[column] in ("TRUE", "FALSE"), "Unexpected binary annotation")
            records.append(
                observation(
                    job,
                    prop,
                    row[column],
                    "category",
                    f"{row['article']} · {column} flag",
                    "Garcia et al. (2026), Data S1, doi:10.1002/pro.70453",
                )
            )
    check(len(registry) == 614 and len(studies) == 11, "Unexpected study coverage")
    check(
        joint == {("TRUE", "TRUE"): 462, ("TRUE", "FALSE"): 79, ("FALSE", ""): 56, ("", ""): 17},
        "Inconsistent expression and solubility annotations",
    )
    # The joint counts describe published labels. No soluble yield was measured here.
    return (
        registry,
        records,
        dict(
            studies=dict(studies),
            sensitivity={key: sensitivity(groups) for key, groups in counts.items()},
            expressed_and_soluble=joint["TRUE", "TRUE"],
            expressed_and_insoluble=joint["TRUE", "FALSE"],
            unexpressed_without_solubility=joint["FALSE", ""],
            both_unreported=joint["", ""],
        ),
    )


def antibodies(path):
    import openpyxl

    data = pinned(path, ANTIBODIES_SHA)
    with zipfile.ZipFile(io.BytesIO(data)) as source:
        workbook = openpyxl.load_workbook(
            io.BytesIO(source.read(SUPPLEMENT)), read_only=True, data_only=True
        )
    registry, records = [], []
    try:
        rows = iter(workbook["152 MAb data"].values)
        groups, fields = next(rows), next(rows)
        check(
            groups[16] == "Nano DSF" and fields[17:19] == ("Tm1 (°C)", "Tagg (°C)"),
            "Assay columns differ from Supplementary Table 1",
        )
        for row in rows:
            if not any(value is not None for value in row):
                continue
            check(row[0] == f"mAb {len(registry) + 1}", "Unexpected antibody identifier")
            job = f"A{len(registry) + 1:03d}"
            registry.append(dict(job=job))
            for index, key in ((17, "thermal_stability"), (18, "aggregation")):
                value = "" if row[index] is None else str(row[index]).strip()
                if value in ("", "NA"):
                    continue
                records.append(
                    observation(
                        job,
                        key,
                        value,
                        "°C",
                        f"Nano DSF · {fields[index]}",
                        "Bailly et al. (2020), Table S1, doi:10.1080/19420862.2020.1743053",
                    )
                )
    finally:
        workbook.close()
    censored = sum(r["property"] == "aggregation" and r["value"] == ">90" for r in records)
    check(len(registry) == 152 and censored == 5, "Unexpected antibody or censoring count")
    return registry, records, dict(aggregation_right_censored=censored)


def verify(folder, material, expected):
    registry, records, counts = material
    source = folder / "input"
    table(source / "jobs.tsv", "job", registry)
    table(source / "biophysics.tsv", COLUMNS, records)
    output = folder / "report"
    status = archive(source, output)
    with (output / "measurements.tsv").open(encoding="utf-8", newline="") as handle:
        check(list(csv.DictReader(handle, delimiter="\t")) == records, "Observation values changed")
    for entry in status["biophysics"]["coverage"]:
        n = expected.get(entry["property"], 0)
        check(
            entry["measured_only"] == n and entry["unreported"] == len(registry) - n,
            "Incorrect coverage or evidence type",
        )
    return dict(inputs=len(registry), records=len(records), measured=expected, **counts)


def run(design_path, antibody_path, out):
    a = designs(design_path)
    b = antibodies(antibody_path)
    out.mkdir(parents=True, exist_ok=False)
    stats = dict(
        soluble_expression=expression(),
        designs=verify(out / "designs", a, dict(solubility=541, oligomeric_state=426)),
        antibodies=verify(out / "antibodies", b, dict(thermal_stability=151, aggregation=151)),
        sources=dict(designs=DESIGNS_SHA, antibodies=ANTIBODIES_SHA, expression=EXPRESSION_SHA),
    )
    save(out / "verification.json", stats)
    print(f"Verified three sources. Results in {out / 'verification.json'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--designs", type=Path, required=True, help="Garcia et al., Data S1 (CSV)")
    parser.add_argument(
        "--antibodies", type=Path, required=True, help="Bailly et al., supplement (ZIP)"
    )
    parser.add_argument("--out", type=Path, required=True, help="New directory")
    args = parser.parse_args()
    run(args.designs, args.antibodies, args.out)
