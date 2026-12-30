"""Run the standalone step 005 programs without changing the caller's environment."""

import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

PROGRAMS = {
    "score": "005_final_score.py",
    "submit": "run_final_evaluation.py",
    "verify": "verify_final_scores.py",
}


def run(action, options):
    if not {"-h", "--help"}.intersection(options):
        required = ("openpyxl",) if action == "verify" else ("pandas", "openpyxl")
        missing = [name for name in required if find_spec(name) is None]
        if missing:
            raise ImportError(
                f"Missing {', '.join(missing)}. Install the evaluation extra from the "
                "repository with python -m pip install '.[evaluation]'"
            )
    script = Path(__file__).resolve().with_name(PROGRAMS[action])
    # Match the submission and verification defaults. An explicit --output takes precedence.
    defaults = ["--output", "final_evaluation"] if action == "score" else []
    return subprocess.run([sys.executable, "-u", str(script), *defaults, *options]).returncode
