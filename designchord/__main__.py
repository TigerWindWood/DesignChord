"""DesignChord command line."""

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .doctor import diagnose


def parser():
    p = argparse.ArgumentParser(
        prog="designchord", description="Trace design proposals through AlphaFold 3 validation."
    )
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    doctor = sub.add_parser("doctor", help="Check local dependencies and optional AF3 paths")
    doctor.add_argument("-c", "--config", type=Path, help="Check a trusted AF3 configuration")
    doctor.add_argument(
        "--af3-cpu-test",
        type=Path,
        metavar="NEW_DIR",
        help="Run the configured AF3 data stage on a tiny synthetic input with empty MSAs",
    )
    for name, detail in (
        ("demo", "Exercise a synthetic offline example"),
        ("prepare", "Import or propose sequences and make an AF3 job plan"),
        ("worker", "Execute one job or a whole plan"),
        ("collect", "Audit and summarize existing predictions"),
        ("run", "Prepare a fresh plan, run AF3 locally and collect"),
    ):
        cmd = sub.add_parser(name, help=detail)
        cmd.add_argument("-o", "--out", required=True, type=Path, help="Run directory")
        if name in ("run", "prepare"):
            cmd.add_argument(
                "-c", "--config", type=Path, required=True, help="Trusted JSON configuration"
            )
        if name == "worker":
            cmd.add_argument("--job", help="One ID from jobs.txt. Default runs all serially")
            cmd.add_argument("--stage", choices=("auto", "features", "inference"), default="auto")
            cmd.add_argument(
                "--retry",
                action="store_true",
                help="Archive invalid outputs after a successful retry",
            )
        if name == "collect":
            cmd.add_argument("--results", type=Path, help="AF3 output root (default OUT/af3)")
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.cmd == "doctor":
            diagnose(args.config, args.af3_cpu_test)
            return 0

        from .demo import demo
        from .plan import prepare
        from .results import collect
        from .runner import worker

        if args.cmd == "demo":
            print("Synthetic demonstration only. No model was run.")
            stats = demo(args.out)
        else:
            if args.cmd in ("prepare", "run"):
                plan = prepare(args.config, args.out)
                print(
                    f"Prepared {len(plan['jobs'])} jobs from {plan['proposals']} proposals "
                    f"({plan['distinct_inputs']} distinct inputs)"
                )
                if not plan["jobs"]:
                    print("No inputs meet min_methods. See support.tsv. No prediction is needed.")
                if args.cmd == "prepare":
                    return 0
            if args.cmd == "worker":
                worker(args.out, args.job, args.stage, args.retry)
                return 0
            if args.cmd == "run":
                worker(args.out)
            stats = collect(args.out, getattr(args, "results", None))
        print(json.dumps(stats, indent=2))
        report = args.out / ("run" if args.cmd == "demo" else "") / "report"
        print(f"Report: {report / 'index.html'}")
        return 0 if stats["complete"] == stats["jobs"] else 2
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, ImportError) as exc:
        print(f"DesignChord: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
