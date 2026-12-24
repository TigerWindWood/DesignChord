"""Reproduce the synthetic analyses and published ProteinGym summary statistics offline."""

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

EX = ROOT / "examples/verification/checks"


def demo():
    from designchord.checks.blind import check_record
    from designchord.checks.labels import register
    from designchord.checks.table import audit, require
    from designchord.checks.timing import compare

    registration = register("demo", "v1", ["item_A", "item_B"])
    require(
        registration["opened_inputs"] == 0 and not registration["content_verified"],
        "Identifier registration did not preserve the expected access restrictions",
    )
    summary, rows = audit(EX / "demo.json")
    require(
        [r["recomputed"] for r in rows] == [15, 25] and summary["differences"] == 0,
        "The recalculated means differ from the reference values",
    )
    print("PASS  Registered two identifiers without reading source files.")
    for r in rows:
        print(
            f"PASS  {r['set']} | mean across observations {r['raw_mean']:.3f} | mean across units {r['recomputed']:.3f}"
        )
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        cfg = json.loads((EX / "demo.json").read_text(encoding="utf8"))
        cfg.pop("sha256")
        (root / "config.json").write_text(json.dumps(cfg), encoding="utf8")

        def source(k):
            return (EX / cfg[k]).read_text(encoding="utf8")

        def write(k, s):
            (root / cfg[k]).write_text(s, encoding="utf8")

        write("rows", source("rows"))
        write("reference", source("reference").replace("reading\t15", "reading\t16"))
        changed, checks = audit(root / "config.json")
        require(
            changed["differences"] == 1 and checks[0]["abs_error"] == 1,
            "The altered reference mean was not detected",
        )
        print("PASS  Detected the altered reference mean (absolute difference of 1).")
        write("reference", source("reference"))
        write("rows", source("rows").replace("holdout\tC", "holdout\tA"))
        try:
            audit(root / "config.json")
        except ValueError as e:
            require("split leakage" in str(e), str(e))
        else:
            raise ValueError("intentional leakage undetected")
        print("PASS  Detected unit A in both the development and holdout sets.")
    obj = json.loads((EX / "receipt_demo.json").read_text(encoding="utf8"))
    anchor = check_record(obj)["fingerprint"]
    require(check_record(obj, anchor)["metadata"] == "unchanged", "unexpected change")
    changed = check_record({**obj, "revision": "v2"}, anchor)
    require(
        changed["metadata"] == "changed" and changed["outcome"] == "not_evaluated",
        "The modified metadata did not produce the expected verification status",
    )
    print("PASS  Detected the metadata revision without examining study outcomes.")
    t = compare(EX / "times.tsv")
    require(
        t["matched"] == 2 and t["states"] == {"fresh": 4, "reused": 2, "failed": 1},
        "timing audit failed",
    )
    print(
        "PASS  Timing comparison included two matched pairs and excluded two reused runs and one failed run."
    )
    print("DEMO_OK  All synthetic checks passed.")


def reproduce(out):
    from designchord.checks.replicates import sensitivity
    from designchord.checks.table import audit, require
    from designchord.io import save
    from designchord.verification_delivery import deliver

    demo()
    estimates = sensitivity(EX / "replicates.tsv", "case", "batch", "repeat", "reading")
    require(estimates["details"][0]["se_clusters"] == 2, "unexpected cluster estimate")
    benchmark, comparisons = audit(EX.parent / "proteingym/public.json")
    require(
        (
            benchmark["rows"],
            benchmark["checks"],
            benchmark["differences"],
            benchmark["missing_values"],
        )
        == (21049, 97, 0, 17),
        "The recalculated ProteinGym statistics differ from the reference results",
    )
    print(
        "PASS  All 97 ProteinGym summaries agree within tolerance. The source contains 17 missing values."
    )
    result = {
        "benchmark": benchmark,
        "flat_mean_gap_over_0.01": sum(
            abs(row["recomputed"] - row["raw_mean"]) > 0.01 for row in comparisons
        ),
        "replicates": estimates,
        "reports": {},
    }
    for name, config, expected, count, checks in (
        ("instrument", "task-v2.json", "PASS", 15, 18),
        ("paired", "task.json", "PASS_WITH_LIMITS", 32, 16),
    ):
        fixture = EX.parent / name
        report, folder = deliver(fixture / config, fixture / "data", out)
        observed = report["counts"]["unique_observations"]
        compared = sum(item["count"] for item in report["comparison_summary"])
        require(
            (report["status"], observed, compared, report["model_invocations"])
            == (expected, count, checks, 0),
            f"{name} deviates from the reference analysis. See {folder / 'report.md'}",
        )
        if name == "paired":
            require(
                [i["code"] for i in report["issues"]] == ["evidence_unavailable"],
                "The reported evidence gaps differ from those specified for this example",
            )
        print(f"{expected}  {name} | {observed} observations | {compared} comparisons")
        result["reports"][name] = {
            "status": expected,
            "report": (folder / "report.md").relative_to(out.resolve()).as_posix(),
        }
    save(out / "replay.json", result)
    print(f"REPLAY_OK  {out / 'replay.json'}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--out",
        type=Path,
        default=Path("runs/verification-demo"),
        help="Directory for the verification reports and replay.json",
    )
    args = cli.parse_args()
    try:
        reproduce(args.out)
    except (ValueError, OSError, RuntimeError) as exc:
        cli.exit(1, f"Replay failed: {exc}\n")
