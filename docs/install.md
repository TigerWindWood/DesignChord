# Install and check DesignChord

Run these commands from the checkout. Use a fresh environment for DesignChord and keep each model in its existing runtime. Load the site's Conda or Python module first when needed. Keep machine-specific settings in a private file such as `examples/local.json`.

## Conda

[environment.yml](../environment.yml) installs the CPU dependencies and build tools. This environment does not include model code, model weights, Java or Nextflow.

```bash
conda env create -p "$PWD/.conda" -f environment.yml
conda activate "$PWD/.conda"
python -m pip install --no-index --no-build-isolation --no-deps .
python -m pip check
designchord doctor
designchord demo -o runs/demo
```

If you already have a compatible Python 3.10 or newer, you can instead create a private environment with `python3 -m venv .venv`, activate it with `source .venv/bin/activate`, then use `python -m pip install .`.

## Offline Conda cache

When the solver has no usable index, you can rebuild a small subset of a trusted environment from its existing archives. Use the same operating system, CPU architecture and compatible system libraries. Use this only with a trusted prefix and caches. Explicit installation skips dependency solving. The helper follows Conda dependency records, skips virtual packages, and verifies the SHA-256 of each archive before writing a local manifest. Missing records or archives stop the export. Keep the manifest private.

Set `SOURCE_PREFIX` to the original environment and `PACKAGE_CACHE` to its package cache. Repeat `--cache` if your site has more than one. The requested packages must be installed by Conda in the source environment. Pip-only packages need a wheelhouse. The example uses a local wheelhouse for the runtime dependencies.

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

Include `numpy gemmi zstandard` after `wheel` if all three packages are Conda-managed in the source environment. With all dependencies installed, you can omit `--find-links "$WHEELHOUSE"`. Check that the source contains Python 3.10 or newer and setuptools 66 or newer.

## Slow network

On a compatible machine with the same Python minor version and platform, prepare wheels in an empty folder. Check the architecture with `uname -m`. A GPU model name does not identify the host CPU. If needed, set `TRUSTED_INDEX` to your organization's HTTPS package mirror for this command. Pip verifies TLS by default. Avoid mixing indexes.

```bash
mkdir wheelhouse
PIP_CONFIG_FILE=/dev/null PIP_EXTRA_INDEX_URL= \
  python -m pip wheel --index-url "${TRUSTED_INDEX:-https://pypi.org/simple}" \
  --wheel-dir wheelhouse .
```

Copy the wheelhouse to the destination, activate a fresh compatible Conda environment with pip, and run `python -m pip install --no-index --find-links wheelhouse designchord`. Keep the wheels outside version control.

## Test an existing AF3 installation

Set `AF3_PYTHON`, `AF3_ROOT`, `AF3_MODELS` and `AF3_DATABASES` to your own paths before using [the example](../examples/af3.json). If your installation needs environment activation or shared modules, `AF3_PYTHON` can point to an executable wrapper that activates that environment and forwards all arguments to its Python interpreter. Only use trusted configurations.

```bash
designchord doctor -c examples/af3.json
designchord doctor -c examples/af3.json --af3-cpu-test runs/af3-check
```

The first command imports the three core libraries and checks the configured executable, working directory and any supplied data directories. It does not execute the model command or inventory the databases. The second uses the configured runner, including its extra arguments, with a synthetic six-residue monomer, one seed, empty MSAs and an empty template list. It requests the data stage only, hides CUDA devices, and limits the subprocess to 120 seconds. The check validates chain identity, seed and feature fields in the returned JSON. It never runs the design engines or reads the configured proposal files. Use a new directory each time. Check `runner.log` there for failures.

An installation can pass this check and still fail database searches or GPU inference. Test those on a suitable compute node with your authorized resources. For the CPU regression suite, run `python -m unittest discover -s tests -v`. With Nextflow and Java available, run `bash tests/smoke_nextflow.sh` to exercise an external test double, restart, filtering, an empty intersection and error handling.
