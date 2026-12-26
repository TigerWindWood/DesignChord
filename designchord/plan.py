"""Build a reproducible input snapshot and an origin-to-job crosswalk."""

import csv
import os
import re
import shutil
from pathlib import Path

from . import __version__
from .generation import propose
from .io import (
    check,
    command,
    digest,
    fasta,
    fields,
    fingerprint,
    lock,
    positive,
    read_json,
    resolve,
    save,
    slug,
    table,
    writing,
)
from .structure import one_chain

ALPHABET = set("ACDEFGHIKLMNPQRSTVWYX")
DEFAULT_AF3 = {"seeds": [1, 2, 3, 4, 5], "samples": 5, "recycles": 10, "mode": "msa_free"}
AF_KEYS = "command cwd db_dir model_dir samples seeds mode recycles extra_args version_tag"
RESERVED = {
    "json_path",
    "input_dir",
    "output_dir",
    "model_dir",
    "db_dir",
    "run_data_pipeline",
    "run_inference",
    "num_seeds",
    "num_diffusion_samples",
    "num_recycles",
    "norun_data_pipeline",
    "norun_inference",
}


def sequence(value):
    check(isinstance(value, str), "Expected a protein sequence")
    seq = "".join(value.split()).upper()
    check(seq and set(seq) <= ALPHABET, "Expected a single unmodified protein sequence")
    return seq


def seeds(values):
    check(
        isinstance(values, list)
        and values
        and all(type(x) is int and 0 <= x <= 2**32 - 1 for x in values)
        and len(set(values)) == len(values),
        "Seeds must be distinct nonnegative 32-bit integers",
    )
    return values


def _sampling_defaults():
    """Read only numeric prediction settings when preparing a new plan."""
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    if not base.is_absolute():
        base = Path.home() / ".config"
    path = base / "designchord" / "af3-defaults.json"
    try:
        values = read_json(path)
        fields(values, "seeds samples recycles", "sampling defaults")
        if "seeds" in values:
            seeds(values["seeds"])
        for key in ("samples", "recycles"):
            if key in values:
                positive(values[key], key)
    except FileNotFoundError:
        return {}
    except ValueError as exc:
        raise ValueError(f"Invalid sampling defaults in {path}: {exc}") from exc
    return values


def af_settings(raw, root):
    fields(raw, AF_KEYS, "af3")
    opts = {**DEFAULT_AF3, **_sampling_defaults(), **raw}
    positive(opts["samples"], "samples")
    opts["seeds"] = seeds(opts["seeds"]).copy()
    positive(opts["recycles"], "recycles")
    check(opts["mode"] in ("msa_free", "search"), "Use msa_free or search for plain sequences")
    if "command" in opts:
        opts["command"] = command(opts["command"], root)
    for key in ("cwd", "model_dir", "db_dir"):
        if key in opts:
            opts[key] = str(resolve(root, opts[key]))
    opts.setdefault("cwd", str(root))
    extra = opts.get("extra_args", [])
    check(
        isinstance(extra, list)
        and all(
            isinstance(a, str) and a.startswith("--") and a[2:].split("=")[0] not in RESERVED
            for a in extra
        ),
        "Use --flag=value entries in extra_args. DesignChord owns AF3 I/O and sampling flags",
    )
    return opts


def sampling_summary(plan):
    """Describe the saved prediction plan, including any imported seed lists."""
    opts = plan["af3"]
    counts = {len(job["seeds"]) for job in plan["jobs"].values()}
    if not counts:
        return ""

    def quantity(n, noun):
        return f"{n} {noun}" if n == 1 else f"{n} {noun}s"

    if len(counts) == 1:
        seed_count = quantity(next(iter(counts)), "seed")
    else:
        seed_count = f"{min(counts)} to {max(counts)} seeds"
    samples = quantity(opts["samples"], "sample")
    recycles = (
        quantity(opts["recycles"], "recycle")
        if "recycles" in opts
        else "the predictor's default recycle count"
    )
    return f"The plan specifies {seed_count} per input, {samples} per seed and {recycles}."


def single(seq, opts):
    protein = {"id": "A", "sequence": sequence(seq)}
    if opts["mode"] == "msa_free":
        protein.update(unpairedMsa="", pairedMsa="", templates=[])
    return {
        "dialect": "alphafold3",
        "version": 1,
        "sequences": [{"protein": protein}],
        "modelSeeds": opts["seeds"],
    }


def source_records(source, root):
    fields(source, "method path reference", "source")
    f = resolve(root, source["path"])
    default = source.get("method")
    ref = resolve(root, source["reference"]) if source.get("reference") else None
    if f.is_dir() and (f / "results/all_designs.csv").is_file():
        f = f / "results/all_designs.csv"
    if f.is_dir() or f.suffix.lower() == ".json":
        paths = sorted(f.glob("*.json")) if f.is_dir() else [f]
        for p in paths:
            data = read_json(p)
            check(isinstance(data, dict) and "name" in data, f"Not a native AF3 input: {p}")
            yield default, data["name"], data, ref, p
    elif f.suffix.lower() in (".fa", ".faa", ".fasta"):
        for label, seq in fasta(f):
            yield default, label, seq, ref, f
    elif f.suffix.lower() in (".tsv", ".csv"):
        with f.open(encoding="utf-8-sig", newline="") as handle:
            rows = csv.DictReader(handle, delimiter="\t" if f.suffix.lower() == ".tsv" else ",")
            check("sequence" in (rows.fieldnames or []), f"{f}: missing sequence column")
            for line, row in enumerate(rows, 2):
                seq = (row["sequence"] or "").strip()
                if f.name == "all_designs.csv" and not seq and not row.get("seq_id"):
                    continue  # ProteinDJ also emits fold-only rows.
                label = row.get("id") or row.get("description") or f"{f.stem}_{line}"
                ref_path = resolve(f.parent, row["reference"]) if row.get("reference") else ref
                yield default or row.get("method"), label, seq, ref_path, f
    else:
        raise ValueError(f"Unknown input format: {f}")


def native(data, base):
    """Normalize relative MSA and template paths without changing the original files."""
    check(
        data.get("dialect") == "alphafold3"
        and type(data.get("version")) is int
        and data["version"] in (1, 2, 3, 4),
        "Expected native alphafold3 JSON version 1 to 4",
    )
    for key in ("bondedAtomPairs", "userCCD", "userCCDPath"):
        check(not data.pop(key, None), f"Unsupported AF3 field {key}")
    fields(data, "name dialect version modelSeeds sequences", "protein job")
    check(isinstance(data.get("sequences"), list), "Expected a sequences list")
    seeds(data.get("modelSeeds"))
    proteins, prepared = {}, set()
    assets = {}

    def resolve_asset(obj, key):
        check(isinstance(obj, dict), "Malformed MSA or template object")
        name = key + "Path"
        if obj.get(name) is not None:
            check(
                obj.get(key) is None and data["version"] >= 2, f"Conflicting or unsupported {name}"
            )
            path = resolve(base, obj[name])
            check(path.is_file(), f"Missing {path}")
            obj[name] = str(path)
            if str(path) not in assets:
                assets[str(path)] = digest(path)
            return True
        return obj.get(key) is not None

    for entity in data.get("sequences", []):
        check(
            isinstance(entity, dict) and set(entity) == {"protein"},
            "Only unmodified protein entities are supported",
        )
        p = entity["protein"]
        fields(
            p,
            "id sequence modifications unpairedMsa unpairedMsaPath pairedMsa pairedMsaPath templates description",
            "protein",
        )
        check(
            p.get("modifications") in (None, []),
            "Modified residues need a separate coordinate mapping",
        )
        p["sequence"] = sequence(p["sequence"])
        ids = p["id"] if isinstance(p["id"], list) else [p["id"]]
        check(ids, "Missing chain ID")
        for chain in ids:
            check(
                isinstance(chain, str) and re.fullmatch("[A-Z]+", chain) and chain not in proteins,
                f"Invalid or duplicate chain {chain}",
            )
            proteins[chain] = p["sequence"]
        a, b = resolve_asset(p, "unpairedMsa"), resolve_asset(p, "pairedMsa")
        check(a == b, "Supply both MSA fields or neither")
        templates = p.get("templates")
        if templates is not None:
            check(isinstance(templates, list), "Expected a list of templates")
            for template in templates:
                check(resolve_asset(template, "mmcif"), "Missing template mmCIF")
        prepared.add(a and b and templates is not None)
    check(proteins, "Job has no protein chains")
    return proteins, not all(prepared), assets


def prepare(config_path, output):
    config_path, output = Path(config_path).resolve(), Path(output).resolve()
    cfg, root = read_json(config_path), config_path.parent
    fields(cfg, "sources af3 generation min_methods shared_only", "config")
    shared_only = cfg.get("shared_only", False)
    check(type(shared_only) is bool, "shared_only must be a boolean")
    opts = af_settings(cfg.get("af3", {}), root)
    threshold = positive(cfg.get("min_methods", 2), "min_methods")
    output.mkdir(parents=True, exist_ok=True)
    with lock(output / ".prepare.lock"):
        check(
            not any(p.name != ".prepare.lock" for p in output.iterdir()),
            f"{output} is not empty. Reuse with worker/collect or choose a new directory.",
        )
        jobs, origins, inputs, keys, refs = {}, [], [], {}, {}
        specs = {}
        seen_names = set()
        for source in cfg.get("sources", []):
            count = 0
            for method, label, value, ref, path in source_records(source, root):
                count += 1
                # Unlabelled native inputs do not contribute to model overlap.
                if not isinstance(value, dict) or method is not None:
                    method = slug(method, "method").lower()
                if isinstance(value, dict):
                    name = slug(value.pop("name"), "AF3 name")
                    payload = value
                else:
                    name, payload = None, single(value, opts)
                inputs.append((method, label, payload, ref, str(path), "imported", name))
            check(count, f"Source has no sequence records: {source['path']}")
        if "generation" in cfg:
            for method, label, seq, ref, header in propose(cfg["generation"], root, output):
                inputs.append((method, label, single(seq, opts), ref, header, "generated", None))
        check(inputs, "Provide sequence sources or an external model configuration")
        # Preserve native job names when an identical FASTA record is also present.
        archive_rows = []
        for method, label, payload, ref, origin, kind, name in sorted(
            inputs, key=lambda x: x[-1] is None
        ):
            proteins, search, assets = native(payload, Path(origin).parent)
            key = fingerprint({"payload": payload, "assets": assets})
            job = keys.get(key) or name or "dc_" + key[:20]
            if name and name != job:
                raise ValueError(
                    f"Native jobs {job} and {name} have identical inputs. Use one native name."
                )
            if job not in jobs:
                check(job.lower() not in seen_names, f"Name collision for {job}")
                seen_names.add(job.lower())
                spec = dict(payload, name=job)
                specs[job] = spec
                jobs[job] = dict(
                    job=job,
                    seeds=payload["modelSeeds"],
                    proteins=proteins,
                    data_pipeline=search,
                    assets=assets,
                    sha=fingerprint(spec),
                    methods=[],
                )
                keys[key] = job
            check(keys.get(key) == job, f"{job}: different inputs share the same name")
            if method and method not in jobs[job]["methods"]:
                jobs[job]["methods"].append(method)
            reference = ""
            if ref is not None:
                check(len(proteins) == 1, "Backbone recovery is defined only for a single chain")
                if ref not in refs:
                    check(
                        ref.suffix.lower() in (".pdb", ".cif", ".mmcif"),
                        "Expected PDB or mmCIF reference",
                    )
                    n = len(one_chain(ref)[1][0])
                    dst = output / "references" / (digest(ref) + ref.suffix.lower())
                    dst.parent.mkdir(exist_ok=True)
                    if not dst.exists():
                        shutil.copyfile(ref, dst)
                    refs[ref] = (n, str(dst.relative_to(output)))
                size, reference = refs[ref]
                check(
                    size == len(next(iter(proteins.values()))) and size >= 3,
                    f"{label}: reference length mismatch",
                )
            origins.append(
                dict(job=job, method=method, id=label, reference=reference, origin=origin)
            )
            # Keep source provenance in the preselection archive only.
            archive_rows.append(dict(origins[-1], kind=kind))
        for j in jobs.values():
            j["methods"].sort()
        selected = {
            k: j for k, j in jobs.items() if not shared_only or len(j["methods"]) >= threshold
        }
        table(output / "origins.tsv", "job method id reference origin kind", archive_rows)
        table(
            output / "support.tsv",
            "job n_methods methods meets_min_methods selected sequences",
            (
                dict(
                    job=name,
                    n_methods=len(j["methods"]),
                    methods=",".join(j["methods"]),
                    meets_min_methods=int(len(j["methods"]) >= threshold),
                    selected=int(name in selected),
                    sequences="|".join(k + "=" + v for k, v in j["proteins"].items()),
                )
                for name, j in jobs.items()
            ),
        )
        (output / "inputs").mkdir()
        for name in selected:
            save(output / "inputs" / (name + ".json"), specs[name])
        plan = dict(
            version=__version__,
            af3=opts,
            min_methods=threshold,
            shared_only=shared_only,
            proposals=len(origins),
            distinct_inputs=len(jobs),
            jobs=selected,
            origins=[o for o in origins if o["job"] in selected],
        )
        jobs = selected
        table(
            output / "jobs.tsv",
            "job methods chains expected_samples data_pipeline json",
            (
                dict(
                    job=name,
                    methods=",".join(j["methods"]),
                    chains=len(j["proteins"]),
                    expected_samples=len(j["seeds"]) * opts["samples"],
                    data_pipeline=j["data_pipeline"],
                    json=f"inputs/{name}.json",
                )
                for name, j in jobs.items()
            ),
        )
        with writing(output / "jobs.txt") as f:
            for name in jobs:
                f.write(name + "\n")
        with writing(output / "candidates.fasta") as f:
            for name, j in jobs.items():
                for chain, seq in j["proteins"].items():
                    f.write(f">{name}|{chain}\n{seq}\n")
        plan["plan_id"] = fingerprint(plan)
        save(output / "plan.json", plan)
    return plan


def validate_input(out, job):
    path = out / "inputs" / (job["job"] + ".json")
    check(fingerprint(read_json(path)) == job["sha"], f"Input changed: {path}")
    for filename, original in job["assets"].items():
        check(digest(filename) == original, f"External input changed: {filename}")
    return path


def load_plan(out):
    plan = read_json(Path(out) / "plan.json")
    stamp = plan.pop("plan_id")
    check(stamp == fingerprint(plan), "Plan changed. Prepare a fresh run.")
    plan["plan_id"] = stamp
    return plan
