"""Validate AF3 sample directories. Never count a root-level winner twice."""

import csv
import json
import math
import re
import statistics
from pathlib import Path

import numpy as np

from .biophysics import biophysical_evidence
from .checks.composition import generated_report
from .evidence_report import write_evidence
from .io import check, digest, lock, read_json, save, table, writing
from .plan import load_plan, validate_input
from .structure import contents, inspect, one_chain, rmsd

PATTERN = re.compile(r"seed-([0-9]+)_sample-([0-9]+)")
SAMPLE_COLUMNS = (
    "job seed sample status ptm iptm ca_plddt ranking_score has_clash model summary error"
)
JOB_COLUMNS = (
    "job status n_methods methods shared expected valid seeds_complete "
    "median_ptm median_iptm median_ca_plddt clash_fraction "
    "best_seed best_sample best_score best_model error"
)
RECOVERY_COLUMNS = "job reference seed sample ca_rmsd_angstrom"
ORIGIN_COLUMNS = "job method id reference median_ca_rmsd_angstrom valid expected status"


def exact_file(folder, names):
    found = [
        folder / (name + suffix)
        for name in dict.fromkeys(names)
        for suffix in ("", ".zst")
        if (folder / (name + suffix)).is_file()
    ]
    check(len(found) == 1, f"{folder.name}: expected one {names[0]} variant, got {len(found)}")
    return found[0]


def metric(d, key, low=0, high=1):
    value = d.get(key)
    check(
        type(value) in (int, float) and math.isfinite(value) and low <= value <= high,
        f"Invalid or absent {key}",
    )
    return float(value)


def summary_score(path, multimer):
    d = json.loads(contents(path))
    check(isinstance(d, dict), f"Invalid confidence JSON {path}")
    clash = d.get("has_clash")
    check(type(clash) in (int, float, bool) and clash in (0, 1), "Missing or invalid has_clash")
    return dict(
        ptm=metric(d, "ptm"),
        iptm=metric(d, "iptm") if multimer else None,
        ranking_score=metric(d, "ranking_score", -100, 1.5),
        has_clash=int(clash),
    )


def sample_files(folder, name):
    prefix = f"{name}_{folder.name}_"
    model = exact_file(folder, [prefix + "model.cif", "model.cif"])
    summary = exact_file(folder, [prefix + "summary_confidences.json", "summary_confidences.json"])
    return model, summary


def check_output_metadata(path, job):
    """Use AF3's optional input echo to catch accidental folder swaps."""
    data = read_json(path)
    check(
        isinstance(data, dict)
        and isinstance(data.get("name"), str)
        and data["name"].lower() == job["job"].lower()
        and data.get("modelSeeds") == job["seeds"],
        "AF3 data JSON has a different job name or seeds",
    )
    seen = {}
    for entity in data["sequences"]:
        protein = entity["protein"]
        ids = protein["id"]
        for chain in ids if isinstance(ids, list) else [ids]:
            check(chain not in seen, "Duplicate chain in AF3 data JSON")
            seen[chain] = protein["sequence"]
    check(seen == job["proteins"], "Inconsistent proteins in AF3 data JSON")


def validate_job(folder, job, count, references=None):
    """Return one row per planned sample, additional errors, and per-reference RMSDs."""
    name = folder.name
    expected = {(s, i) for s in job["seeds"] for i in range(count)}
    samples, errors, recovery = [], [], []
    if folder.is_dir():
        echo = folder / (name + "_data.json")
        if echo.is_file():
            try:
                check_output_metadata(echo, job)
            except (OSError, ValueError, TypeError, KeyError) as exc:
                errors.append(f"Output metadata: {exc}")
        for entry in folder.iterdir():
            m = PATTERN.fullmatch(entry.name)
            if m and entry.is_dir():
                key = tuple(map(int, m.groups()))
                if key not in expected or entry.name != f"seed-{key[0]}_sample-{key[1]}":
                    errors.append("Unplanned sample " + entry.name)
    scores = {}
    csvs = [
        folder / n
        for n in [name + "_ranking_scores.csv", "ranking_scores.csv"]
        if (folder / n).is_file()
    ]
    if csvs:
        try:
            check(len(csvs) == 1, "Ambiguous ranking CSV files")
            with csvs[0].open(encoding="utf-8-sig", newline="") as f:
                for record in csv.DictReader(f):
                    key = (int(record["seed"]), int(record["sample"]))
                    check(key in expected and key not in scores, f"Unexpected ranking row {key}")
                    scores[key] = float(record["ranking_score"])
            check(set(scores) == expected, "Incomplete ranking CSV")
        except (KeyError, ValueError, TypeError, OSError, csv.Error) as exc:
            errors.append(f"Ranking CSV: {exc}")
    for seed, sample in sorted(expected):
        sub = folder / f"seed-{seed}_sample-{sample}"
        row = dict(job=job["job"], seed=seed, sample=sample, status="missing")
        try:
            check(sub.is_dir(), "Missing sample directory")
            row["status"] = "invalid"
            model, summary = sample_files(sub, name)
            values = summary_score(summary, len(job["proteins"]) > 1)
            if (seed, sample) in scores:
                check(
                    math.isclose(values["ranking_score"], scores[seed, sample], abs_tol=0.0051),
                    "Ranking CSV disagrees with summary",
                )
                # The CSV can have more precision than the rounded summary JSON.
                values["ranking_score"] = scores[seed, sample]
            data, confidence = inspect(model, job["proteins"])
            for ref, xyz in (references or {}).items():
                recovery.append(
                    dict(
                        job=job["job"],
                        reference=ref,
                        seed=seed,
                        sample=sample,
                        ca_rmsd_angstrom=round(rmsd(next(iter(data.values()))[1], xyz), 5),
                    )
                )
            row.update(
                values,
                ca_plddt=round(confidence, 4),
                model=str(model),
                summary=str(summary),
                status="ok",
            )
        except (
            ValueError,
            TypeError,
            RuntimeError,
            ArithmeticError,
            OSError,
            KeyError,
            IndexError,
            np.linalg.LinAlgError,
        ) as exc:
            row["error"] = f"{sub.name}: {exc}"
        samples.append(row)
    return samples, errors, recovery


def median(values):
    valid = [x for x in values if x is not None]
    return round(statistics.median(valid), 6) if valid else None


def summarize(job, rows, extra, threshold):
    valid = [r for r in rows if r["status"] == "ok"]
    errors = list(extra) + [r["error"] for r in rows if r["status"] != "ok"]
    if not errors:
        status = "complete"
    elif extra or any(r["status"] == "invalid" for r in rows):
        status = "invalid"
    else:
        status = "incomplete" if valid else "missing"
    complete = {s for s in job["seeds"] if all(r["status"] == "ok" for r in rows if r["seed"] == s)}
    res = dict(
        job=job["job"],
        n_methods=len(job["methods"]),
        methods=",".join(job["methods"]),
        shared=int(status == "complete" and len(job["methods"]) >= threshold),
        expected=len(rows),
        valid=len(valid),
        status=status,
        seeds_complete=len(complete),
        error=" | ".join(errors[:3]),
    )
    if status == "complete":
        best = max(valid, key=lambda r: (r["ranking_score"], -r["seed"], -r["sample"]))
        res.update(
            best_seed=best["seed"],
            best_sample=best["sample"],
            best_score=best["ranking_score"],
            best_model=best["model"],
            clash_fraction=round(sum(r["has_clash"] for r in valid) / len(valid), 6),
        )
        # A seed is a replicate. Samples within a seed are not independent methods.
        for key in ("ptm", "iptm", "ca_plddt"):
            res["median_" + key] = median(
                median(r[key] for r in valid if r["seed"] == s) for s in job["seeds"]
            )
    return res


def collect(out, results=None, *, biophysics=None):
    out = Path(out).resolve()
    root = Path(results).resolve() if results else out / "af3"
    plan = load_plan(out)
    with lock(out / ".collect.lock"):
        dest = out / "report"
        if biophysics is not None:
            check(
                not Path(biophysics).resolve().is_relative_to(dest.resolve()),
                "Keep the biophysical source table outside the report directory",
            )
        records, evidence = biophysical_evidence(biophysics, plan["jobs"])
        dest.mkdir(exist_ok=True)
        marker = dest / "status.json"
        marker.unlink(missing_ok=True)
        refs_by_job, refs = {}, {}
        for origin in plan["origins"]:
            ref = origin["reference"]
            if ref:
                if ref not in refs:
                    check(digest(out / ref) == Path(ref).stem, f"Reference changed: {ref}")
                    refs[ref] = one_chain(out / ref)[1][1]
                refs_by_job.setdefault(origin["job"], {})[ref] = refs[ref]
        index, summaries, medians = {}, [], {}
        synthetic = plan.get("demo", False)
        with writing(dest / "samples.tsv") as sf, writing(dest / "recovery.tsv") as rf:
            writers = [
                csv.DictWriter(f, cols.split(), delimiter="\t", lineterminator="\n")
                for f, cols in [(sf, SAMPLE_COLUMNS), (rf, RECOVERY_COLUMNS)]
            ]
            for writer in writers:
                writer.writeheader()
            for name, job in plan["jobs"].items():
                folder = root / name
                alternate = root / name.lower()
                if not folder.exists() and alternate.is_dir():
                    folder = alternate
                synthetic = synthetic or (folder / ".synthetic").is_file()
                sample_rows, errors, distances = validate_job(
                    folder, job, plan["af3"]["samples"], refs_by_job.get(name)
                )
                try:
                    validate_input(out, job)
                    if folder != alternate and alternate.is_dir():
                        check(
                            folder.samefile(alternate),
                            "Ambiguous case variants of the output directory",
                        )
                    marker_path = folder / ".designchord.json"
                    if marker_path.exists():
                        receipt = read_json(marker_path)
                        check(
                            receipt["plan_id"] == plan["plan_id"]
                            and receipt["job"] == name
                            and receipt["stage"] == "af3",
                            "Output belongs to another run or stage",
                        )
                        if "feature_sha" in receipt and results is None:
                            check(
                                receipt["feature_sha"]
                                == digest(out / "features" / name / (name + "_data.json")),
                                "Prediction uses older or modified features",
                            )
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    errors.append(f"Provenance: {exc}")
                writers[0].writerows(sample_rows)
                writers[1].writerows(distances)
                r = summarize(job, sample_rows, errors, plan["min_methods"])
                summaries.append(r)
                index[name] = r
                if r["status"] == "complete":
                    for ref in refs_by_job.get(name, {}):
                        medians[(name, ref)] = median(
                            median(
                                d["ca_rmsd_angstrom"]
                                for d in distances
                                if d["reference"] == ref and d["seed"] == s
                            )
                            for s in job["seeds"]
                        )
        summaries.sort(key=lambda x: (-x["n_methods"], x["job"]))
        shared = [x for x in summaries if x["shared"] and x["status"] == "complete"]
        table(dest / "candidates.tsv", JOB_COLUMNS, summaries)
        table(dest / "shared.tsv", JOB_COLUMNS, shared)
        with writing(dest / "shared.fasta") as fasta_out:
            for r in shared:
                name = r["job"]
                for chain, seq in plan["jobs"][name]["proteins"].items():
                    fasta_out.write(f">{name}|{chain} methods={r['methods']}\n{seq}\n")
        table(
            dest / "origins.tsv",
            ORIGIN_COLUMNS,
            (
                dict(
                    o,
                    median_ca_rmsd_angstrom=medians.get((o["job"], o["reference"])),
                    **{k: index[o["job"]][k] for k in ("valid", "expected", "status")},
                )
                for o in plan["origins"]
            ),
        )
        with writing(dest / "retry.txt") as f:
            for r in summaries:
                if r["status"] != "complete":
                    f.write(r["job"] + "\n")
        write_evidence(
            dest, dict.fromkeys(plan["jobs"], ""), records, evidence, synthetic=synthetic
        )
        stats = dict(
            plan_id=plan["plan_id"],
            biophysics=evidence,
            composition=generated_report(
                out,
                dest / "composition",
                synthetic=synthetic,
                demo=plan.get("demo", False),
                expected=plan["proposals"],
            ),
            jobs=len(summaries),
            origins=len(plan["origins"]),
            synthetic=synthetic,
            proposals=plan["proposals"],
            distinct_inputs=plan["distinct_inputs"],
            complete=sum(x["status"] == "complete" for x in summaries),
            shared=len(shared),
            samples_valid=sum(x["valid"] for x in summaries),
            samples_expected=sum(x["expected"] for x in summaries),
            results=str(root),
        )
        from .viewer import render

        render(dest, summaries, stats, plan)
        save(marker, stats)
        return stats
