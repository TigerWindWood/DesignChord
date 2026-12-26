"""Installation diagnostics and optional verification of the AF3 data pipeline."""

import importlib
import os
import platform
import shutil
import sys
from pathlib import Path

from . import __version__
from .io import check, fields, invoke, read_json, save


def _check_paths(opts):
    cwd = Path(opts["cwd"])
    check(cwd.is_dir() and os.access(cwd, os.X_OK), f"Cannot enter AF3 cwd: {cwd}")
    cmd = opts.get("command")
    check(cmd, "Set af3.command in the configuration to check a local AF3 installation")
    exe = cmd[0]
    if os.sep in exe:
        exe = str(cwd / exe)
    check(shutil.which(exe), f"AF3 executable unavailable: {exe}")
    if len(cmd) > 1 and cmd[1].endswith(".py"):
        script = cwd / cmd[1]
        check(script.is_file() and os.access(script, os.R_OK), f"Unreadable AF3 script: {script}")
    print("The AF3 executable and working directory are accessible.")
    for key in ("model_dir", "db_dir"):
        if key not in opts:
            print(f"No path was specified for AF3 {key}. The directory check was omitted.")
            continue
        path = Path(opts[key])
        check(path.is_dir() and os.access(path, os.R_OK | os.X_OK), f"Unreadable {key}: {path}")
        check(next(path.iterdir(), None) is not None, f"Empty {key}: {path}")
        print(f"The AF3 {key} directory is readable and contains files or subdirectories.")


def _probe(opts, out):
    from .plan import single
    from .runner import build_args, validate_features

    name = "dc_cpu_check"
    out = Path(out).resolve()
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    source, dest = out / "input.json", out / "output"
    dest.mkdir()
    # No user sequences, searches, inference, or sequence generation models in the installation check.
    data = dict(single("ACDEFG", {"mode": "msa_free", "seeds": [1]}), name=name)
    save(source, data)
    args = build_args(opts, source, dest, data_pipeline=True, inference=False)
    env = dict(os.environ, CUDA_VISIBLE_DEVICES="", JAX_PLATFORMS="cpu")
    invoke(args, opts["cwd"], out / "runner.log", env=env, timeout=120)
    result = dest / name / f"{name}_data.json"
    validate_features(result, {"job": name, "proteins": {"A": "ACDEFG"}, "seeds": [1]})
    print(f"AF3 data-stage round trip passed: {result}")
    print("The test excludes MSA and template searches, parameter loading and GPU inference.")


def diagnose(config=None, probe_dir=None):
    check(config is not None or probe_dir is None, "--af3-cpu-test requires --config")
    print(f"DesignChord {__version__} | Python {platform.python_version()} | {platform.machine()}")
    print(f"Interpreter: {sys.executable}")
    for name in ("numpy", "gemmi", "zstandard"):
        mod = importlib.import_module(name)
        print(f"{name} {mod.__version__}")
    print("Nextflow:", shutil.which("nextflow") or "optional, unavailable")
    if config is None:
        return
    from .plan import af_settings

    path = Path(config).resolve()
    cfg = read_json(path)
    fields(cfg, "sources af3 generation min_methods shared_only", "config")
    opts = af_settings(cfg.get("af3", {}), path.parent)
    _check_paths(opts)
    if probe_dir is not None:
        _probe(opts, probe_dir)
    else:
        print("Static checks only. No external program was launched.")
