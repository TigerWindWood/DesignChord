"""Generate versioned reports for the verification of archived observations."""

import csv
import json
import platform
import subprocess
import sys
from collections import Counter
from decimal import Decimal
from fnmatch import fnmatchcase
from pathlib import Path
from tempfile import TemporaryDirectory

from . import __version__
from .checks.table import natural_fields, natural_path_key, open_text
from .io import check, digest, fingerprint, lock, read_json, save, slug, writing
from .verification import Verification, indexed, key_of
from .verification_io import READ_ERRORS, Bundle, Evidence, parse_json, sha


def software():
    root = Path(__file__).resolve().parent
    names = (
        "__main__.py",
        "__init__.py",
        "checks/table.py",
        "io.py",
        "verification.py",
        "verification_io.py",
        "verification_delivery.py",
    )
    try:
        if not (root.parent / ".git").exists():
            raise FileNotFoundError("Installed outside a source checkout")
        rev = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        rev = None
    return dict(
        designchord=__version__,
        git_base=rev,
        python=sys.version.split()[0],
        platform=platform.platform(),
        code_sha256={n: digest(root / n) for n in names},
    )


def evidence_limits(cfg, bundle, ev, strict):
    for gap in cfg.get("availability", []):
        files = list(gap.get("paths", []))
        missing = [file for file in files if bundle.file_hash(file) is None]
        patterns = gap.get("archive_patterns", [])
        if patterns:
            check(bundle.zip is not None, "archive_patterns requires a ZIP input")
            if not any(fnmatchcase(n.lower(), p) for n in bundle.members for p in patterns):
                missing.extend(patterns)
        if missing:
            ev.issue(
                "evidence_unavailable",
                ", ".join(missing),
                gap["role"],
                "source material",
                gap["limitation"],
                severity="error" if strict else "warning",
            )


def export_rows(folder, filename, rows, primary):
    rows = list(rows)
    fields = list(dict.fromkeys([*primary, *(k for row in rows for k in row)]))

    # A JSON key remains reversible even when identifiers contain punctuation.
    def cells(row):
        return {
            k: json.dumps(v, ensure_ascii=False, separators=(",", ":"))
            if isinstance(v, (tuple, list, dict))
            else v
            for k, v in row.items()
        }

    with writing(folder / filename) as handle:
        writer = csv.DictWriter(handle, fields, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(cells(r) for r in rows)


def render(folder, cfg, audit):
    n = audit["counts"]
    task = cfg["task"]
    lines = [
        f"# Verification report · {task['id']}",
        "",
        f"**{audit['status']}** · Task version {task['version']} · "
        f"Errors {audit['errors']} · Warnings {audit['warnings']}",
        "",
        "## Objective",
        "",
        task["definition"],
        "",
        "## Data coverage",
        "",
        "| Record | Count |",
        "|---|---:|",
        f"| Registered entities | {n['candidates']} |",
        f"| Source records | {n['origins']} |",
        f"| Records in specified output tables | {n['model_outputs']} |",
        f"| Expected observations | {n['planned']} |",
        f"| Observation rows read | {n['observation_rows']} |",
        f"| Distinct observation keys | {n['unique_observations']} |",
        f"| Duplicate rows | {n['duplicate_observations']} |",
        "",
        "| Observation type | Data source | Identifying fields | Distinct keys |",
        "|---|---|---|---:|",
    ]
    for kind, spec in cfg["kinds"].items():
        levels = ", ".join(f"`{k}` ({v})" for k, v in spec["axes"].items())
        lines.append(
            f"| `{kind}` | {spec.get('category', 'Unspecified')} | {levels} | "
            f"{n['by_kind'].get(kind, 0)} |"
        )
    for ledger in audit["records"].get("validation_ledgers", []):
        relation = (
            "separate record" if ledger["evidence_class"] == "separate_record" else "same source"
        )
        lines.extend(
            [
                "",
                f"**Review table** · `{ledger['file']}` ({relation})",
                "",
                f"The verifier matched {ledger['linked_rows']} of the {ledger['scoped_keys']} "
                f"expected observations. {ledger['relationship']}",
            ]
        )
    lines.extend(
        [
            "",
            "## Numerical comparisons",
            "",
            "For each summary, the signed difference is the archived value minus the recalculated "
            "value. For a review table, it is the review value minus the original observation.",
            "",
        ]
    )
    if audit["comparison_summary"]:
        lines.extend(
            [
                "| Source | Metric | Comparisons | Outside tolerance | Maximum absolute difference | Unit |",
                "|---|---|---:|---:|---:|---|",
            ]
        )
        for item in audit["comparison_summary"]:
            lines.append(
                f"| `{item['file']}` | {item['metric']} | {item['count']} | {item['failed']} | "
                f"{item['max_abs_delta']} | {item['unit']} |"
            )
    else:
        lines.append("No numerical comparisons were available for this analysis.")
    if audit["issues"]:
        lines.extend(
            [
                "",
                "## Discrepancies and limitations",
                "",
                ("The first 20 entries are shown below. " if len(audit["issues"]) > 20 else "")
                + "The [diagnostic table](issues.tsv) identifies all affected records.",
                "",
            ]
        )
        for issue in audit["issues"][:20]:
            loc = issue["file"]
            label = issue["severity"].capitalize()
            if issue["code"] == "evidence_unavailable":
                lines.append(
                    f"- **{label}** · {issue['field']} (`{loc}`) was unavailable. {issue['actual']}"
                )
                continue
            if issue["row"] is not None:
                loc += f", row {issue['row']}"
            observed = "no value" if issue["actual"] is None else f"`{issue['actual']}`"
            lines.append(
                f"- **{label}** · `{issue['code']}` in `{loc}` "
                f"({issue['field']}). Expected `{issue['expected']}` and observed {observed}."
            )
    lines.extend(
        [
            "",
            "## Interpretation",
            "",
            "The analysis assesses the consistency of archived records and any specified file "
            "checksums. It does not rerun models or establish experimental validity or independence.",
            "",
        ]
    )
    lines.extend(f"- {note}" for note in cfg.get("interpretation", []))
    lines.extend(
        [
            "",
            "## Supporting records",
            "",
            "[Recalculated summaries](summary.tsv) · [Individual comparisons](comparisons.tsv) · "
            "[Source observations](observations.tsv) · [Audit record](audit.json) · "
            "[Task specification](task.json) · [Checksums](SHA256SUMS)",
        ]
    )
    with writing(folder / "report.md") as out:
        out.write("\n".join(lines) + "\n")


def _write_report(folder, cfg, audit, engine, ev, outputs):
    save(folder / "task.json", cfg)
    save(folder / "audit.json", audit)
    export_rows(
        folder,
        "candidates.tsv",
        engine.entities.values() if engine else [],
        ["target", "candidate"],
    )
    export_rows(
        folder,
        "origins.tsv",
        engine.origins if engine else [],
        ["target", "candidate", "origin"],
    )
    export_rows(
        folder,
        "model_outputs.tsv",
        outputs,
        ["target", "candidate", "output_type", "producer", "output_key"],
    )
    std = [
        dict(
            r,
            observation_key=k,
            registration="invalid"
            if k in engine.invalid or k not in engine.planned
            else "registered",
        )
        for k, r in (engine.observation_rows if engine else [])
    ]
    export_rows(
        folder,
        "observations.tsv",
        std,
        ["target", "candidate", "kind", "observation_key", "evidence"],
    )
    export_rows(
        folder,
        "comparisons.tsv",
        ev.comparisons,
        [
            "file",
            "row",
            "key",
            "field",
            "metric",
            "unit",
            "stored",
            "recomputed",
            "delta",
            "tolerance",
            "passed",
        ],
    )
    export_rows(
        folder,
        "summary.tsv",
        engine.summary_rows.values() if engine else [],
        ["target", "candidate", *(engine.summary_fields if engine else [])],
    )
    export_rows(
        folder,
        "issues.tsv",
        audit["issues"],
        [
            "severity",
            "code",
            "file",
            "row",
            "key",
            "field",
            "expected",
            "actual",
            "delta",
            "tolerance",
        ],
    )
    render(folder, cfg, audit)
    products = {
        p.name: digest(p)
        for p in sorted(folder.iterdir(), key=natural_path_key)
        if p.is_file() and p.name != "SHA256SUMS"
    }
    with writing(folder / "SHA256SUMS") as f:
        for filename, hashval in products.items():
            f.write(f"{hashval}  {filename}\n")
    products["SHA256SUMS"] = digest(folder / "SHA256SUMS")
    return products


def _matches_report(folder, products):
    return (
        not folder.is_symlink()
        and folder.is_dir()
        and {p.name for p in folder.iterdir()} == set(products)
        and all(
            not (folder / name).is_symlink()
            and (folder / name).is_file()
            and digest(folder / name) == checksum
            for name, checksum in products.items()
        )
    )


def _check_report_paths(root, base, source):
    """Check resolved paths before opening the lock or writing any report files."""
    for path in (
        base,
        base / "audits",
        base / ".lock",
        base / "definition.json",
        base / "latest.json",
    ):
        resolved = path.resolve()
        check(resolved.is_relative_to(root), f"Report path outside output directory: {path}")
        check(not resolved.is_relative_to(source), "Write reports outside the input directory")


def deliver(config, source, out, *, strict=False):
    raw_config = Path(config).read_bytes()
    with open_text(config, raw=raw_config) as stream:
        cfg = parse_json(stream.read())
    check(
        isinstance(cfg, dict)
        and type(cfg.get("schema_version")) is int
        and cfg["schema_version"] == 1,
        "Unsupported verification schema_version",
    )
    check(isinstance(cfg.get("task"), dict), "Missing verification task")
    # Output checks are optional. A stale field name must not silently disable them.
    for name in cfg:
        if name.endswith("_outputs") and name != "model_outputs":
            raise ValueError(f"Unknown output field {name!r}. Use 'model_outputs'.")
    check(
        isinstance(cfg.get("kinds"), dict)
        and cfg["kinds"]
        and all(
            isinstance(spec, dict) and isinstance(spec.get("axes"), dict)
            for spec in cfg["kinds"].values()
        ),
        "Declare observation kinds and axes",
    )
    notes = cfg.get("interpretation", [])
    check(
        isinstance(notes, list) and all(isinstance(note, str) for note in notes),
        "interpretation must be a list of strings",
    )
    task = cfg["task"]
    check(
        isinstance(task["definition"], str) and task["definition"].strip(),
        "Missing task definition",
    )
    project, version = (slug(task[k], k) for k in ("id", "version"))
    root = Path(out).resolve()
    base = root / "report" / "verification" / project / version
    src = Path(source).resolve()
    _check_report_paths(root, base, src)
    ev = Evidence()
    config_id = fingerprint(cfg)
    info = software()
    engine = None
    outputs = []
    archive_sha = None
    with lock(base / ".lock"):
        marker = base / "latest.json"
        save(marker, dict(status="running", config_sha256=config_id))
        frozen = base / "definition.json"
        if frozen.exists():
            old = fingerprint(read_json(frozen))
            if old != config_id:
                ev.issue("task_version_conflict", frozen.name, "config_sha256", old, config_id)
        else:
            save(frozen, cfg)
        try:
            with Bundle(src, ev) as bundle:
                archive_sha = bundle.archive_sha
                if cfg.get("expected_zip_sha256") and archive_sha != cfg["expected_zip_sha256"]:
                    ev.issue(
                        "input_revision",
                        src.name,
                        "zip_sha256",
                        cfg["expected_zip_sha256"],
                        archive_sha,
                    )
                bundle.manifest(cfg.get("checksum_manifest"))
                evidence_limits(cfg, bundle, ev, strict)
                engine = Verification(cfg, bundle, ev)
                engine.run()
                for item in cfg.get("model_outputs", []):
                    rows = engine.tables[item["table"]]
                    indexed(ev, rows, item["key"], engine.path(item["table"]))
                    for row in rows:
                        entity = key_of(row, ("target", "candidate"))
                        if entity not in engine.entities:
                            ev.issue(
                                "unregistered_output",
                                row["_file"],
                                "target/candidate",
                                "registered entity",
                                entity,
                                row=row["_row"],
                            )
                        producer = row.get(item["producer_field"])
                        if not producer:
                            ev.issue(
                                "missing_producer",
                                row["_file"],
                                item["producer_field"],
                                "recorded producer",
                                producer,
                                key=entity,
                                row=row["_row"],
                            )
                        outputs.append(
                            dict(
                                row,
                                output_type=item["type"],
                                producer=producer,
                                output_key=key_of(row, item["key"]),
                            )
                        )
                bundle.check_consumed(cfg.get("checksum_manifest"))
        except READ_ERRORS as exc:
            ev.issue(
                "input_or_contract_error",
                str(getattr(exc, "filename", None) or src.name),
                "input/config",
                "readable evidence and complete task definition",
                str(exc),
            )
        samples = engine.samples if engine else {}
        counts = dict(
            candidates=len(engine.entities) if engine else 0,
            origins=len(engine.origins) if engine else 0,
            model_outputs=len(outputs),
            planned=len(engine.planned) if engine else 0,
            observation_rows=ev.records.get("observation_rows", 0),
            unique_observations=len(samples),
            duplicate_observations=ev.records.get("duplicate_observations", 0),
            by_kind=dict(Counter(k[2] for k in samples)),
            by_source=dict(Counter(r.get("source", "") for r in samples.values())),
            by_evidence=dict(Counter(r.get("evidence", "unregistered") for r in samples.values())),
        )
        summaries = {}
        for value in ev.comparisons:
            key = (value["file"], value["metric"], value["unit"])
            item = summaries.setdefault(
                key,
                dict(file=key[0], metric=key[1], unit=key[2], count=0, failed=0, max_abs_delta="0"),
            )
            item["count"] += 1
            item["failed"] += int(not value["passed"])
            item["max_abs_delta"] = str(
                max(Decimal(item["max_abs_delta"]), abs(Decimal(value["delta"])))
            )
        errors = sum(i["severity"] == "error" for i in ev.issues)
        audit = dict(
            status="FAIL" if errors else ("PASS_WITH_LIMITS" if ev.issues else "PASS"),
            errors=errors,
            warnings=len(ev.issues) - errors,
            task=task,
            config_sha256=config_id,
            task_file_sha256=sha(raw_config),
            archive_sha256=archive_sha,
            software=info,
            counts=counts,
            model_invocations=0,
            strict_evidence=strict,
            field_checks=ev.field_checks,
            tables=ev.table_counts,
            inputs=ev.inventory,
            records=ev.records,
            issues=ev.issues,
            comparison_summary=[summaries[k] for k in sorted(summaries, key=natural_fields)],
        )
        # Sort keyed diagnostics before computing the ID so hash-randomization cannot change it.
        audit["issues"].sort(key=lambda i: json.dumps(i, sort_keys=True, ensure_ascii=False))
        run_id = fingerprint(audit)
        folder = base / "audits" / run_id
        folder.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=folder.parent, prefix=".pending-") as tmp:
            staged = Path(tmp) / "report"
            products = _write_report(staged, cfg, audit, engine, ev, outputs)
            if folder.exists() or folder.is_symlink():
                if not _matches_report(folder, products):
                    message = (
                        "Existing audit differs from replay. Preserve it and use a new output root."
                    )
                    save(marker, dict(status="FAIL", error=message, run=run_id))
                    raise ValueError(message)
            else:
                staged.rename(folder)
        save(
            marker,
            dict(
                status=audit["status"],
                errors=errors,
                warnings=audit["warnings"],
                run=run_id,
                report=f"audits/{run_id}/report.md",
            ),
        )
        return audit, folder
