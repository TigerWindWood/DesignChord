# Installation and environment checks

[Overview](../README.md) · [Workflow reference](workflow.md) · [Verification of archived results](verification.md)

DesignChord runs on Linux and macOS with Python 3.10 or later. The core environment handles data processing and reporting. External models retain their own software environments.

The commands below assume the repository root as the working directory. On a shared system, load the appropriate Python or Conda module first. Keep local paths in a private configuration file such as `examples/local.json`.

## Core environment

The [Conda specification](../environment.yml) includes the CPU dependencies and build tools. Model software, model parameters, Java and Nextflow are separate dependencies.

```bash
conda env create -p "$PWD/.conda" -f environment.yml
conda activate "$PWD/.conda"
python -m pip install --no-index --no-build-isolation --no-deps .
python -m pip check
designchord doctor
designchord demo -o runs/demo
```

With an existing Python installation, a virtual environment is also sufficient. Create it with `python3 -m venv .venv`, activate it with `source .venv/bin/activate` and install the package with `python -m pip install .`.

## Optional final evaluation

The optional evaluation package adds pandas and openpyxl for spreadsheet
support in the [archive evaluator](../designchord/benchmark_final_evaluation/README.md).
It does not install additional design models or model weights. Install the
extra from the repository root in the CPU environment that will read the
benchmark archive.

```bash
python -m pip install '.[evaluation]'
designchord final --help
```

For an offline installation, include `pandas` and `openpyxl` in the environment
or build the wheelhouse with `'.[evaluation]'` and install `'designchord[evaluation]'`.
Only scheduled submission needs the site-specific `dsub` command.

## Offline installation from a Conda cache

If the package index is unavailable, `scripts/conda_cache.py` can reconstruct a subset of a trusted Conda environment from cached archives. The source and destination must share an operating system and CPU architecture and have compatible system libraries.

The script resolves dependencies from installed Conda records, excludes virtual packages and verifies the SHA-256 digest of each archive. A missing record or archive stops the export. The resulting manifest contains local paths and specifies exact packages, so Conda skips dependency resolution during installation. Keep this file private.

`SOURCE_PREFIX` identifies the source environment and `PACKAGE_CACHE` its package cache. Multiple caches can be specified by repeating `--cache`. The export covers only Conda-managed packages. The example below obtains the remaining dependencies from a local directory of Python wheels.

```bash
umask 077
python3 scripts/conda_cache.py --prefix "$SOURCE_PREFIX" --cache "$PACKAGE_CACHE" \
  --out local.explicit python pip setuptools wheel
conda create --offline --copy --no-default-packages -p "$PWD/.conda" --file local.explicit
conda activate "$PWD/.conda"
python -m pip install --no-index --no-build-isolation --find-links "$WHEELHOUSE" .
python -m pip check
designchord doctor
```

If Conda manages all three runtime dependencies, append `numpy gemmi zstandard` to the package list after `wheel`. Once all dependencies are present, `--find-links "$WHEELHOUSE"` is unnecessary. The source environment must include Python 3.10 or later and setuptools 66 or later.

## Installation from prebuilt wheels

Prepare the wheels on a machine with the same Python minor version, operating system and CPU architecture as the destination. Check the host architecture with `uname -m`. The GPU model alone does not identify the host architecture.

The command below uses a single package index. To use an institutional mirror, set `TRUSTED_INDEX` to its HTTPS URL. The default is PyPI.

```bash
mkdir wheelhouse
PIP_CONFIG_FILE=/dev/null PIP_EXTRA_INDEX_URL= \
  python -m pip wheel --index-url "${TRUSTED_INDEX:-https://pypi.org/simple}" \
  --wheel-dir wheelhouse .
```

Transfer the `wheelhouse` directory to the destination and activate a compatible environment with pip. Install the package with `python -m pip install --no-index --find-links wheelhouse designchord`. Exclude the wheel archives from version control.

## Diagnostics for an existing AlphaFold 3 installation

The [example configuration](../examples/af3.json) refers to four site-specific variables, `AF3_PYTHON`, `AF3_ROOT`, `AF3_MODELS` and `AF3_DATABASES`. Where module loading or environment activation is necessary, `AF3_PYTHON` may identify an executable wrapper that forwards its arguments to the intended interpreter. Use only trusted configurations.

```bash
designchord doctor -c examples/af3.json
designchord doctor -c examples/af3.json --af3-cpu-test runs/af3-check
```

| Diagnostic | Coverage | Limitations |
| --- | --- | --- |
| `doctor -c` | Imports the three core libraries and checks the executable, working directory and configured data directories. | Checks paths without invoking AF3 or inspecting individual database records. |
| `doctor -c … --af3-cpu-test` | Checks the chain identity, seed and feature fields returned by the AF3 data pipeline for a synthetic six-residue monomer. | Uses one seed, empty alignments and an empty template list. The test covers neither database searches nor GPU inference. |

The CPU test uses the configured runner and its additional arguments. It hides CUDA devices and imposes a 120-second timeout. The test uses a new directory for each invocation and records diagnostics in `runner.log`. It leaves the sequence generation programs and user-supplied files untouched.

## Software tests

Run `python -m unittest discover -s tests -v` for the regression suite. With Java and Nextflow installed, `bash tests/smoke_nextflow.sh` checks execution and restart using a simulated external program. The cases include input filtering, an empty intersection between methods and error handling.
