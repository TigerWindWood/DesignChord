"""Test double. Generates only artificial CA coordinates. Never use for scientific inference."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from designchord.demo import fixtures
from designchord.io import save
from designchord.plan import native

p = argparse.ArgumentParser()
p.add_argument("--json_path", required=True, type=Path)
p.add_argument("--output_dir", required=True, type=Path)
p.add_argument("--run_data_pipeline", choices=["true", "false"], required=True)
p.add_argument("--run_inference", choices=["true", "false"], required=True)
p.add_argument("--num_diffusion_samples", type=int)
p.add_argument("--num_recycles")
p.add_argument("--model_dir")
p.add_argument("--db_dir")
p.add_argument("--fail", choices=["yes", "no"], default="no")
a = p.parse_args()
if a.fail == "yes":
    raise SystemExit(17)
data = json.loads(a.json_path.read_text())
name = data["name"]
if a.run_data_pipeline == "true":
    for entity in data["sequences"]:
        entity["protein"].update(unpairedMsa="", pairedMsa="", templates=[])
proteins, need_data, _ = native(data, a.json_path.parent)
if need_data:
    raise SystemExit(18)
if a.run_inference == "true":
    job = {"job": name, "seeds": data["modelSeeds"], "proteins": proteins}
    fixtures(a.output_dir, job, a.num_diffusion_samples)
save(a.output_dir / name / (name + "_data.json"), data)
