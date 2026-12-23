#!/usr/bin/env bash
# Launch real Nextflow processes with the synthetic prediction CLI.
set -euo pipefail
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
root="$(mktemp -d "${TMPDIR:-/tmp}/designchord-smoke.XXXXXXXX")"
echo "Smoke test files are in $root"
cd "$root"
export NXF_ANSI_LOG=false
python3 - "$repo" <<'PY'
import json
import sys
from pathlib import Path

repo = Path(sys.argv[1])
config = json.loads((repo / "tests/offline.json").read_text())
config["sources"][0]["path"] = str(repo / "examples/proposals.tsv")
config["af3"]["command"] = [sys.executable, str(repo / "tests/fake_af3.py")]
for label, minimum in [("shared", 2), ("empty", 3), ("failed", 2)]:
    plan = dict(config, shared_only=True, min_methods=minimum)
    if label == "failed":
        plan["af3"]["extra_args"] = ["--fail=yes"]
    Path(label + ".json").write_text(json.dumps(plan))
PY

run_workflow() {
    nextflow run "$repo/main.nf" --out "$root/$1" "${@:2}"
}
run_workflow all --settings "$repo/tests/offline.json" > fresh.log 2>&1
run_workflow all > resume.log 2>&1
run_workflow shared --settings "$root/shared.json" > shared.log 2>&1
run_workflow empty --settings "$root/empty.json" > empty.log 2>&1
if run_workflow failed --settings "$root/failed.json" > failed.log 2>&1; then
    echo 'Expected a nonzero status from the failing fixture' >&2
    exit 1
fi
grep -q 'exited with status 17' failed.log
test ! -e failed/report/status.json
python3 - <<'PY'
import json
from pathlib import Path

for directory, jobs, samples in [("all", 2, 8), ("shared", 1, 4), ("empty", 0, 0)]:
    root = Path(directory)
    stats = json.loads((root / "report/status.json").read_text())
    assert stats["complete"] == stats["jobs"] == jobs
    assert stats["samples_valid"] == stats["samples_expected"] == samples
    assert stats["shared"] == min(1, jobs)
    assert len(list(root.glob("attempts/*/*/invocation.json"))) == jobs * 2
    if jobs:
        assert stats["synthetic"]
print("Nextflow checks passed for new runs, resume, filtering, no overlap and error propagation.")
PY
