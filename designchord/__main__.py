"""Command-line interface for DesignChord."""

import argparse
import csv
import json
import sys
from pathlib import Path

from . import __version__, benchmark_final_evaluation
from .doctor import diagnose


def parser():
    p = argparse.ArgumentParser(
        prog="designchord",
        description="Test and compare protein sequence generation models.",
    )
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True, title="Commands", metavar="COMMAND")
    doctor = sub.add_parser(
        "doctor",
        help="Check software dependencies and installation paths",
        description="Check the local environment and, if configured, the AF3 installation.",
    )
    doctor.add_argument(
        "-c", "--config", type=Path, help="Path to a trusted AF3 configuration file"
    )
    doctor.add_argument(
        "--af3-cpu-test",
        type=Path,
        metavar="NEW_DIR",
        help="Test AF3 data preparation on a synthetic monomer with empty alignments",
    )
    verify = sub.add_parser(
        "verify",
        help="Verify archived observations and recalculate summary statistics",
        description="Assess the completeness and numerical reproducibility of an archived analysis.",
    )
    verify.add_argument(
        "-c",
        "--config",
        type=Path,
        required=True,
        help="Versioned analysis specification in JSON format",
    )
    verify.add_argument(
        "--input",
        type=Path,
        required=True,
        help="Directory or ZIP archive containing the source records",
    )
    verify.add_argument(
        "-o", "--out", type=Path, required=True, help="Output directory for the verification report"
    )
    strict_help = "Treat missing supporting material as an error"
    verify.add_argument("--strict-evidence", action="store_true", help=strict_help)
    final = sub.add_parser(
        "final",
        help="Score or verify an archived four-mode benchmark (step 005)",
        description=(
            "Use completed single-chain benchmark archives with 18 shared sites. "
            "The default result directory is final_evaluation."
        ),
    )
    final.add_argument(
        "action",
        choices=benchmark_final_evaluation.PROGRAMS,
        help="score locally (--check for preflight), submit a CPU job (--prepare-only writes "
        "the job without submitting), or verify saved results",
    )
    final.add_argument(
        "options", nargs=argparse.REMAINDER, help="Pass --help after the action for its options"
    )
    assess = sub.add_parser(
        "assess", help="Compare archived, anonymous forecasts against experimental observations"
    )
    mode = assess.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true", help="Run a synthetic example offline")
    mode.add_argument("--predictions", type=Path, help="Fixed anonymous forecast TSV")
    assess.add_argument("--outcomes", type=Path, help="Observation TSV for the second stage")
    assess.add_argument("--anchor", help="Fingerprint retained independently at registration")
    assess.add_argument("-o", "--out", type=Path, required=True, help="Assessment directory")
    composition = sub.add_parser(
        "composition",
        help="Summarize lengths and amino acid frequencies in an archive or a reference structure",
    )
    composition.add_argument(
        "--input",
        required=True,
        type=Path,
        help="Run directory, proposal TSV/CSV or reference PDB/mmCIF",
    )
    composition.add_argument("--synthetic", action="store_true", help="Label demonstration data")
    composition.add_argument("--lang", choices=("en", "zh"), default="en", help="Report language")
    composition.add_argument("-o", "--out", required=True, type=Path, help="New report directory")
    agreement = sub.add_parser(
        "consensus",
        help="Compare archived within-model and between-model agreement",
        description="Visualize reported kappa means and standard deviations for one study.",
    )
    mode = agreement.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true", help="Published question-answering example")
    mode.add_argument("--synthetic", action="store_true", help="Four fictional configurations")
    mode.add_argument("--input", type=Path, help="TSV of archived kappa estimates")
    agreement.add_argument("--lang", choices=("en", "zh"), default="en", help="Report language")
    agreement.add_argument("-o", "--out", required=True, type=Path, help="New report directory")
    consensus = sub.add_parser(
        "site-consensus",
        help="Report site agreement from archived anonymous counts",
        description="Summarize coverage and bounds on full-panel unanimity from a count table.",
    )
    consensus.add_argument("--input", required=True, type=Path, help="Archived count TSV")
    consensus.add_argument("--methods", required=True, type=int, help="Planned panel size")
    consensus.add_argument("--synthetic", action="store_true", help="Label example data")
    consensus.add_argument("-o", "--out", required=True, type=Path, help="New report directory")
    evidence = sub.add_parser(
        "evidence", help="Assess archived biophysical observations independently of structure files"
    )
    evidence.add_argument(
        "--input",
        type=Path,
        required=True,
        help="Registry TSV or a directory with jobs.tsv or mapping.tsv",
    )
    evidence.add_argument(
        "--biophysics",
        type=Path,
        help="Observation table (default: biophysics.tsv beside the registry)",
    )
    evidence.add_argument("--synthetic", action="store_true", help="Identify a synthetic dataset")
    evidence.add_argument("-o", "--out", type=Path, required=True, help="New report directory")
    for name, detail in (
        ("demo", "Generate an example report from synthetic data"),
        ("prepare", "Record sequence provenance and prepare structure prediction inputs"),
        ("worker", "Process one or more jobs from an existing run"),
        ("collect", "Check sample coverage and summarize structural predictions"),
        ("run", "Compare model outputs with local structure prediction"),
    ):
        cmd = sub.add_parser(name, help=detail, description=detail + ".")
        cmd.add_argument("-o", "--out", required=True, type=Path, help="Run directory")
        if name in ("run", "prepare"):
            cmd.add_argument(
                "-c",
                "--config",
                type=Path,
                required=True,
                help="Path to a trusted workflow configuration in JSON format",
            )
        if name == "worker":
            cmd.add_argument(
                "--job", help="Job identifier from jobs.txt. By default, jobs run sequentially."
            )
            cmd.add_argument(
                "--stage",
                choices=("auto", "features", "inference"),
                default="auto",
                help="Processing stage (default auto)",
            )
            cmd.add_argument(
                "--retry",
                action="store_true",
                help="Keep the previous output when its replacement passes all checks",
            )
        if name in ("collect", "run"):
            cmd.add_argument(
                "--biophysics",
                type=Path,
                metavar="TSV",
                help="Report existing measurements and predictions of biophysical properties",
            )
        if name == "collect":
            mode = cmd.add_mutually_exclusive_group()
            mode.add_argument(
                "--results",
                type=Path,
                help="Directory containing AF3 job outputs (default OUT/af3)",
            )
            mode.add_argument(
                "--verification-config",
                type=Path,
                help="Path to the JSON specification for verification of archived results",
            )
            cmd.add_argument(
                "--verification-input",
                type=Path,
                help="Directory or ZIP archive containing the source records",
            )
            cmd.add_argument("--strict-evidence", action="store_true", help=strict_help)
    return p


def _verify(config, source, out, strict):
    from .verification_delivery import deliver

    audit, folder = deliver(config, source, out, strict=strict)
    print(
        f"{audit['status']} | Unique observations {audit['counts']['unique_observations']} | "
        f"Errors {audit['errors']} | Warnings {audit['warnings']}"
    )
    print(f"Report: {folder / 'report.md'}")
    if audit["issues"]:
        print(f"Diagnostics: {folder / 'issues.tsv'}")
    return 2 if audit["errors"] else 0


def main(argv=None):
    cli = parser()
    args = cli.parse_args(argv)
    try:
        if args.cmd == "final":
            return benchmark_final_evaluation.run(args.action, args.options)
        if args.cmd == "composition":
            from .checks.composition import report

            result = report(args.input, args.out, lang=args.lang, synthetic=args.synthetic)
            if result["source"] == "REFERENCE":
                print(
                    f"REFERENCE | chains: {len(result['chain_lengths'])} | "
                    f"observed residues: {sum(result['chain_lengths'].values())}"
                )
            else:
                print(
                    f"{result['source']} | {len(result['methods'])} methods | "
                    f"{result['pooled']['proposals']} proposals | "
                    f"equal lengths: {result['pooled']['equal_lengths']}"
                )
            print(f"Report: {args.out / 'index.html'}")
            return 0
        if args.cmd == "assess":
            from .checks.assessment import assess

            report = assess(args.out, args.predictions, args.outcomes, args.demo, args.anchor)
            print(f"{report['status']} | Fingerprint {report['fingerprint']}")
            if "endpoints" in report:
                print((args.out / "results" / "metrics.tsv").read_text(encoding="utf-8"), end="")
            return 0
        if args.cmd == "consensus":
            from .checks.consensus import report

            stats = report(args.input, args.out, lang=args.lang, synthetic=args.synthetic)
            print(
                f"{stats['source']} | {stats['models']} models | "
                f"{len(stats['contrasts'])}/{stats['possible_pairs']} pairs reported | "
                f"missing SDs: {stats['missing_sd']}"
            )
            print(f"Report: {args.out / 'index.html'}")
            return 0
        if args.cmd == "site-consensus":
            from .checks.site_consensus import report

            result = report(args.input, args.out, args.methods, synthetic=args.synthetic)
            print(f"{result['source']} | {result['sites']} sites | {result['unknown']} unknown")
            print(f"Report: {args.out / 'index.html'}")
            return 0
        if args.cmd == "evidence":
            from .evidence_report import archive

            stats = archive(args.input, args.out, args.biophysics, synthetic=args.synthetic)
            print(f"{stats['jobs']} inputs | {stats['biophysics']['records']} observations")
            print(f"Report: {args.out / 'index.html'}")
            return 0
        if args.cmd == "verify":
            return _verify(args.config, args.input, args.out, args.strict_evidence)
        if args.cmd == "collect" and (
            args.verification_config or args.verification_input or args.strict_evidence
        ):
            if args.biophysics is not None:
                cli.error("--biophysics applies to structural reports only")
            if not (args.verification_config and args.verification_input):
                cli.error(
                    "Verification requires both --verification-config and --verification-input"
                )
            return _verify(
                args.verification_config, args.verification_input, args.out, args.strict_evidence
            )
        if args.cmd == "doctor":
            diagnose(args.config, args.af3_cpu_test)
            return 0

        from .demo import demo
        from .plan import prepare, sampling_summary
        from .results import collect
        from .runner import worker

        if args.cmd == "demo":
            print("This example uses synthetic coordinates and scores. No models were run.")
            stats = demo(args.out)
        else:
            if args.cmd in ("prepare", "run"):
                plan = prepare(args.config, args.out)
                print(
                    f"Prepared {len(plan['jobs'])} jobs from {plan['proposals']} proposals "
                    f"({plan['distinct_inputs']} distinct inputs)"
                )
                if plan["jobs"]:
                    print(sampling_summary(plan))
                else:
                    print(
                        "No input met the specified method threshold. Method counts are available in support.tsv."
                    )
                if args.cmd == "prepare":
                    return 0
            if args.cmd == "worker":
                worker(args.out, args.job, args.stage, args.retry)
                return 0
            if args.cmd == "run":
                worker(args.out)
            stats = collect(
                args.out,
                getattr(args, "results", None),
                biophysics=getattr(args, "biophysics", None),
            )
        print(json.dumps(stats, indent=2))
        report = args.out / ("run" if args.cmd == "demo" else "") / "report"
        print(f"Report: {report / 'index.html'}")
        return 0 if stats["complete"] == stats["jobs"] else 2
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, ImportError, csv.Error) as exc:
        print(f"DesignChord: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
