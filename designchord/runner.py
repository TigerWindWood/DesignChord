"""Run one AF3 job per process. Only verified attempts become visible to collection."""

import os
import tempfile
from pathlib import Path

from .io import check, digest, invoke, lock, read_json, save
from .plan import load_plan, native, validate_input
from .results import validate_job


def validate_features(path, job):
    data = read_json(path)
    proteins, search, _ = native(data, path.parent)
    check(
        not search
        and data["name"] == job["job"]
        and proteins == job["proteins"]
        and data["modelSeeds"] == job["seeds"],
        f"Incomplete or mismatched features: {path}",
    )


def validate_predictions(folder, job, count):
    samples, extra, _ = validate_job(folder, job, count)
    problems = extra + [r["error"] for r in samples if r["status"] != "ok"]
    check(not problems, "; ".join(problems[:3]))


def build_args(opts, source, dest, data_pipeline, inference):
    check(
        opts.get("command"), "No AF3 command configured. Set af3.command or use collect --results."
    )
    args = opts["command"] + [
        f"--json_path={source}",
        f"--output_dir={dest}",
        "--run_data_pipeline=" + str(data_pipeline).lower(),
        "--run_inference=" + str(inference).lower(),
    ]
    if data_pipeline and opts.get("db_dir"):
        args.append("--db_dir=" + opts["db_dir"])
    if inference:
        if opts.get("model_dir"):
            args.append("--model_dir=" + opts["model_dir"])
        args.append(f"--num_diffusion_samples={opts['samples']}")
        if "recycles" in opts:
            args.append(f"--num_recycles={opts['recycles']}")
    return args + opts.get("extra_args", [])


def run_job(out, plan, name, stage="auto", retry=False):
    check(name in plan["jobs"], f"Unknown job {name}")
    check(stage in ("auto", "features", "inference"), f"Unknown stage {stage}")
    opts, job = plan["af3"], plan["jobs"][name]
    with lock(out / ".locks" / (name + ".lock")):
        source = validate_input(out, job)
        need_data = job["data_pipeline"]
        predict = stage != "features"
        if not predict and not need_data:
            return "input already prepared"
        category = "af3" if predict else "features"
        target = out / category / name
        ready = out / "features" / name / (name + "_data.json")
        if predict and need_data:
            if ready.is_file():
                validate_features(ready, job)
                source, need_data = ready, False
            else:
                check(stage != "inference", "Missing features. Run the features stage first.")

        def validate(folder):
            if predict:
                validate_predictions(folder, job, opts["samples"])
            else:
                validate_features(folder / (name + "_data.json"), job)

        if source == ready:
            marker = read_json(ready.parent / ".designchord.json")
            check(
                marker["job"] == name
                and marker["stage"] == "features"
                and marker["plan_id"] == plan["plan_id"]
                and marker["data_sha"] == digest(ready),
                "Cached features changed or came from another run",
            )
        if target.exists():
            try:
                receipt = read_json(target / ".designchord.json")
                check(
                    receipt["plan_id"] == plan["plan_id"] and receipt["job"] == name,
                    f"Unrelated output: {target}",
                )
                check(receipt["stage"] == category, "Mismatched output stage")
                if source == ready and "feature_sha" in receipt:
                    check(
                        receipt["feature_sha"] == marker["data_sha"],
                        "Prediction uses older features",
                    )
                if not predict:
                    check(receipt["data_sha"] == digest(ready), "Features changed")
                validate(target)
                return "verified existing output"
            except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
                if not retry:
                    raise ValueError(
                        f"Existing output failed checks. Use --retry to archive it: {exc}"
                    ) from exc
        tmp = out / "attempts" / name
        tmp.mkdir(exist_ok=True, parents=True)
        attempt = Path(tempfile.mkdtemp(prefix=category + "-", dir=tmp))
        result_root = attempt / "output"
        result_root.mkdir()
        args = build_args(opts, source, result_root, need_data, predict)
        save(attempt / "invocation.json", {"argv": args, "cwd": opts["cwd"]})
        invoke(args, opts["cwd"], attempt / "runner.log")
        produced = result_root / name
        validate(produced)
        meta = dict(job=name, plan_id=plan["plan_id"], stage=category)
        if source == ready:
            meta["feature_sha"] = marker["data_sha"]
        if not predict:
            meta["data_sha"] = digest(produced / (name + "_data.json"))
        save(produced / ".designchord.json", meta)
        target.parent.mkdir(exist_ok=True)
        old = attempt / "previous"
        if target.exists():
            os.replace(target, old)
        try:
            os.replace(produced, target)
        except OSError:
            if old.exists():
                os.replace(old, target)
            raise
        return "completed"


def worker(out, name=None, stage="auto", retry=False):
    out = Path(out).resolve()
    plan = load_plan(out)
    for key in [name] if name else plan["jobs"]:
        status = run_job(out, plan, key, stage, retry)
        print(f"{key}\t{stage}\t{status}", flush=True)
