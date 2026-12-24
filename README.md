# DesignChord

**Multi-model protein design and structure-based validation**

DesignChord uses multiple models to design protein sequences for a target backbone. It records which models proposed each sequence and uses AlphaFold 3 (AF3) to predict candidate structures. When a reference is available, DesignChord measures how closely each predicted backbone matches the design target.

Reports show model agreement, prediction confidence and structural similarity separately. Each proposal remains linked to its source.

[Verify archived results](docs/verification.md) · [Configuration and outputs](docs/workflow.md) · [Example inputs](examples/)

```mermaid
flowchart TD
  R[RFdiffusion] --> B[Single-chain backbone]
  P[Your PDB file] --> B
  B --> M[ProteinMPNN]
  B --> E[ESM-IF1]
  M --> S[Compare proposals]
  E --> S
  I[FASTA or table] --> S
  S --> F[All or shared inputs]
  J[Native AF3 jobs] --> F
  F --> A[AlphaFold 3]
  X[Existing AF3 outputs] --> C[Check all samples]
  A --> C
  F --> C
  C --> O[Evidence tables and report]
```

## Verify archived results

From a checkout on Linux or macOS, replay the bundled examples with Python 3.10 or later. The verification commands use the standard library and run offline.

```bash
python3 scripts/reproduce_verification.py --out runs/verification-demo
```

Start with `runs/verification-demo/replay.json`. It links to both reports. The instrument example should pass. The paired forecast example deliberately omits a certificate and should report `PASS_WITH_LIMITS`. The public ProteinGym check reproduces 97 published aggregate values within rounding tolerance.

[Verification guide](docs/verification.md) · [Two-model example](examples/verification/paired/task.json) · [Example summary](examples/verification/paired/expected/summary.tsv) · [Numerical comparisons](examples/verification/paired/expected/comparisons.tsv)

## Try it on a CPU

Use Python 3.10 or newer on Linux or macOS. The example uses artificial coordinates and scores. It needs no model installation, GPU, database or network connection after package installation.

```bash
git clone https://github.com/TigerWindWood/DesignChord.git
cd DesignChord
conda env create -p "$PWD/.conda" -f environment.yml
conda activate "$PWD/.conda"
python -m pip install --no-index --no-build-isolation --no-deps .
python -m pip check
designchord doctor
designchord demo -o demo-run
```

See [installation and diagnostics](docs/install.md) for a shared Python, an offline Conda cache, a slow network, and a CPU check of an existing AF3 installation.

Open [the generated report](#read-the-results) at `demo-run/run/report/index.html`. Five proposals collapse to three distinct inputs. Two methods proposed the same sequence, so one input is shared. The report accounts for all 12 synthetic samples.

## Start with your own candidates

```bash
designchord prepare -c examples/shared.json -o runs/first
cat runs/first/support.tsv
```

Replace [the example table](examples/proposals.tsv) with your own `method`, `id` and `sequence` columns. Optionally add `reference` for a PDB or mmCIF backbone. The table below shows what changes when only the method labels change.

| Proposals for the same sequence | Distinct methods | Shared at the default threshold |
| --- | ---: | --- |
| Three samples from a single model | 1 | No |
| Two samples from one model and one from another | 2 | Yes |
| One proposal evaluated with many AF3 seeds | 1 | No |

For plain sequences, agreement means **exact sequence identity** after removing whitespace and normalizing case. For native jobs, the AF3 context must match as well. Use consistent method names across runs. Related models can share biases, and an empty intersection is a valid result.

- [shared.json](examples/shared.json) selects only inputs supported by at least two methods. The complete proposal table remains available.
- [prepare.json](examples/prepare.json) retains every input. This is the default if `shared_only` is omitted.
- [native.json](examples/native.json) imports existing protein-only AF3 JSON jobs. An unlabelled job contributes no design vote.
- [design.json](examples/design.json) calls external single-chain design tools. Supply your own backbone and executable paths.
- [design_cpu.json](examples/design_cpu.json) exercises both sequence models with [a local CPU checkpoint](docs/workflow.md#check-both-sequence-engines-on-a-cpu).
- [af3.json](examples/af3.json) connects an existing local AF3 installation. Use a fresh output directory with each new configuration.

## Run or import AF3

You can pass the selected JSON files in `runs/first/inputs/` to an existing AF3 installation and point the collector at its output root.

```bash
designchord collect -o runs/first --results /path/to/af3_outputs
```

Alternatively, configure [the local runner](docs/workflow.md#running-predictions) and let DesignChord launch AF3.

```bash
designchord run -c examples/af3.json -o runs/local
```

The [Nextflow entry point](main.nf) splits data preparation and inference into separate processes per input. A CPU-only test exercises both stages with a stand-in executable.

```bash
nextflow run main.nf --settings tests/offline.json --out runs/smoke
nextflow run main.nf --out runs/smoke
```

## Read the results

| File under the run directory | Question it answers |
| --- | --- |
| `support.tsv` | Which inputs did multiple methods propose, including those skipped before prediction? |
| `report/index.html` | Did every planned sample pass file and identity checks? |
| `report/shared.tsv` and `report/shared.fasta` | Which shared inputs have complete prediction records? |
| `report/samples.tsv` | Which seed or sample failed, and why? |
| `report/origins.tsv` and `report/recovery.tsv` | How closely did each prediction match its source backbone? |
| `report/retry.txt` | Which jobs still need attention? |

**Complete** means the expected files, identities and metrics passed the checks. **Shared** also requires enough design methods. Neither label establishes experimental folding, binding, stability or biological function. A candidate with low confidence or a clash can still be shared.

For a single-chain NMR reference, [compare each prediction with the full ensemble](docs/workflow.md#compare-a-prediction-with-an-nmr-ensemble) to see how much the choice of conformer affects Cα RMSD.

## Scope and testing

DesignChord orchestrates external programs. The optional design path covers unconditioned single-chain backbones and single-chain sequence proposals. Existing unmodified protein complexes can be imported for AF3 checks. The package contains no model code, weights, databases or private cluster configuration.

```bash
python -m unittest discover -s tests -v
```

The default tests use synthetic coordinates, CLI fixtures and a frozen set of public benchmark statistics. They check file formats, provenance, per-seed aggregation, reference alignment, errors and restart behavior. An [optional integration test](docs/workflow.md#check-both-sequence-engines-on-a-cpu) runs two installed sequence models. Check AF3 separately on the target installation.

## Acknowledgements

The modular workflow was inspired by [ProteinDJ](https://github.com/HardyLaboratory/proteindj) ([Silke et al., Protein Science, 2026](https://doi.org/10.1002/pro.70464)). DesignChord is an independent implementation. Please cite the tools you use and check their individual terms, including those for model parameters.

[RFdiffusion](https://github.com/RosettaCommons/RFdiffusion) · [ProteinMPNN](https://github.com/dauparas/ProteinMPNN) · [ESM-IF1](https://github.com/facebookresearch/esm/tree/main/examples/inverse_folding) · [AlphaFold 3](https://github.com/google-deepmind/alphafold3) · [Nextflow](https://www.nextflow.io/)
