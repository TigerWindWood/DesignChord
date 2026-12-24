"""Run the regression suite and independently verify archived results in one fresh directory."""

import argparse
import contextlib
import importlib.metadata
import os
import platform
import subprocess
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from designchord.evidence_report import archive
from designchord.io import check, digest, read_json, save
from scripts import reproduce_verification, verify_biophysics, verify_ensembles

ROOT = Path(__file__).resolve().parents[1]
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


def replay_cohorts(folder, output):
    results = {}
    for cohort, (registry, records, inputs, n) in COHORTS.items():
        src, dest = folder / cohort / "input", output / cohort
        check(
            digest(src / "jobs.tsv") == registry and digest(src / "biophysics.tsv") == records,
            f"Unexpected revision of {cohort} inputs",
        )
        stats = archive(src, dest)
        check((stats["jobs"], stats["biophysics"]["records"]) == (inputs, n), "Unexpected counts")
        check(digest(dest / "measurements.tsv") == records, "Archived observations changed")
        results[cohort] = stats
    return results


def regression(out):
    inherited = os.environ.get("PYTHONPATH")
    path = str(ROOT) + (os.pathsep + inherited if inherited else "")
    started = time.monotonic()
    with patch.dict(os.environ, PYTHONPATH=path, XDG_CONFIG_HOME=str(out / "empty-config")):
        suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
        with (out / "tests.log").open("w", encoding="utf-8") as log:
            result = unittest.TextTestRunner(verbosity=2, stream=log).run(suite)
    skipped = [dict(test=test.id(), reason=reason) for test, reason in result.skipped]
    summary = dict(
        ran=result.testsRun,
        skipped=skipped,
        failures=len(result.failures),
        errors=len(result.errors),
        expected_failures=len(result.expectedFailures),
        unexpected_successes=len(result.unexpectedSuccesses),
        elapsed_seconds=round(time.monotonic() - started, 3),
    )
    if result.wasSuccessful():
        summary["passed"] = result.testsRun - len(skipped) - len(result.expectedFailures)
    save(out / "tests.json", summary)
    check(
        result.wasSuccessful() and result.testsRun > 0,
        f"Regression failure. See {out / 'tests.log'}",
    )
    return summary


def provenance():
    versions = {p: importlib.metadata.version(p) for p in ("numpy", "gemmi", "zstandard")}
    meta = dict(python=platform.python_version(), packages=versions, revision=None, modified=None)
    if (ROOT / ".git").exists():

        def git(*args):
            return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True).strip()

        meta.update(
            revision=git("rev-parse", "HEAD"),
            modified=bool(git("status", "--porcelain", "--untracked-files=no")),
        )
    return meta


def validate(out, ensembles=None, cohorts=None, registry=None, observations=None):
    out = out.resolve()
    check(observations is None or registry is not None, "An observation table requires a registry")
    out.mkdir(parents=True, exist_ok=False)
    status = dict(
        status="INCOMPLETE", software=provenance(), ensembles=None, cohorts=None, archive=None
    )
    save(out / "validation.json", status)
    try:
        status["tests"] = regression(out)
        status["soluble_expression"] = verify_biophysics.expression()
        with (
            (out / "replay.log").open("w", encoding="utf-8") as log,
            contextlib.redirect_stdout(log),
        ):
            reproduce_verification.reproduce(out / "reference")
        replay = read_json(out / "reference/replay.json")
        status["reference"] = {
            k: replay["benchmark"][k] for k in ("rows", "checks", "differences", "missing_values")
        }
        if ensembles is not None:
            dest = out / "ensembles"
            verify_ensembles.run(ensembles, dest)
            checks = verify_ensembles.read(dest / "ensemble_checks.tsv")
            positive = [x for x in checks if x["test"] == "ensemble"]
            status["ensembles"] = dict(
                ensembles=len(positive),
                negative_controls=len(checks) - len(positive),
                distances=sum(int(x["comparisons"]) for x in positive),
                max_abs_error_A=max(float(x["max_abs_error_A"]) for x in positive),
            )
        if cohorts is not None:
            status["cohorts"] = replay_cohorts(cohorts, out / "cohorts")
        if registry is not None:
            status["archive"] = archive(registry, out / "archive", observations)
        status["status"] = "PASS_WITH_SKIPS" if status["tests"]["skipped"] else "PASS"
    except Exception as exc:
        status.update(status="FAIL", error=str(exc))
        raise
    finally:
        save(out / "validation.json", status)
    print(
        f"{status['status']} | {status['tests']['passed']} passed | {len(status['tests']['skipped'])} skipped"
    )
    print(out / "validation.json")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("-o", "--out", type=Path, required=True, help="New directory")
    cli.add_argument("--ensembles", type=Path, help="Directory of pinned PDB files")
    cli.add_argument("--cohorts", type=Path, help="Output of scripts.verify_biophysics")
    cli.add_argument("--registry", type=Path, help="Additional registry file or archive directory")
    cli.add_argument(
        "--biophysics", type=Path, help="Optional observations for the additional archive"
    )
    args = cli.parse_args()
    validate(args.out, args.ensembles, args.cohorts, args.registry, args.biophysics)
