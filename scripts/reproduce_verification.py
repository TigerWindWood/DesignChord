"""Replay the synthetic verification fixtures and the frozen public benchmark offline."""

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
        "bad registration",
    )
    summary, rows = audit(EX / "demo.json")
    require(
        [r["recomputed"] for r in rows] == [15, 25] and summary["differences"] == 0,
        "wrong averages",
    )
    print("PASS 1  labels only | 2 labels, 0 source files opened")
    for r in rows:
        print(
            f"PASS 2  {r['set']} | row mean {r['raw_mean']:.3f} | equal-object mean {r['recomputed']:.3f}"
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
            "incorrect aggregate not detected",
        )
        print("PASS 3  intentional drift | 1 discrepancy caught, absolute error 1")
        write("reference", source("reference"))
        write("rows", source("rows").replace("holdout\tC", "holdout\tA"))
        try:
            audit(root / "config.json")
        except ValueError as e:
            require("split leakage" in str(e), str(e))
        else:
            raise ValueError("intentional leakage undetected")
        print("PASS 4  intentional overlap | object A flagged across partitions")
    obj = json.loads((EX / "receipt_demo.json").read_text(encoding="utf8"))
    anchor = check_record(obj)["fingerprint"]
    require(check_record(obj, anchor)["metadata"] == "unchanged", "unexpected change")
    changed = check_record({**obj, "revision": "v2"}, anchor)
    require(
        changed["metadata"] == "changed" and changed["outcome"] == "not_evaluated",
        "bad receipt",
    )
    print("PASS 5  altered metadata | changed, outcome not_evaluated")
    t = compare(EX / "times.tsv")
    require(
        t["matched"] == 2 and t["states"] == {"fresh": 4, "reused": 2, "failed": 1},
        "timing audit failed",
    )
    print("PASS 6  synthetic timing | 2 matched pairs, 2 reused rows, 1 failed row")
    print("DEMO_OK | synthetic checks only")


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
        "public benchmark regression",
    )
    print("PASS  ProteinGym | 97/97 summaries within tolerance | 17 missing cells")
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
            f"{name} regression, inspect {folder / 'report.md'}",
        )
        if name == "paired":
            require(
                [i["code"] for i in report["issues"]] == ["evidence_unavailable"],
                "unexpected evidence gap",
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
    cli.add_argument("--out", type=Path, default=Path("runs/verification-demo"))
    args = cli.parse_args()
    try:
        reproduce(args.out)
    except (ValueError, OSError, RuntimeError) as exc:
        cli.exit(1, f"Replay failed: {exc}\n")
