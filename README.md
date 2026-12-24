# DesignChord

**Multi-model protein sequence design and structure-based validation**

DesignChord integrates multiple protein sequence design models with AlphaFold 3 (AF3) to assess how closely predicted structures reproduce a target backbone. Each sequence remains linked to the method that generated it and, where available, to its reference structure.

The analysis distinguishes **sequence overlap** among design methods from **backbone recovery** for an individual sequence. If ProteinMPNN and ESM-IF1 propose the same sequence under identical prediction conditions, DesignChord retains both source records and evaluates a single AF3 input. Each reference structure receives a separate comparison.

[Installation](docs/install.md) · [Methods and configuration](docs/workflow.md) · [Example inputs](examples/) · [Reproducibility](docs/verification.md)

## Analytical framework

```mermaid
flowchart TD
  R[RFdiffusion] --> B[Single-chain backbone]
  P[Reference PDB] --> B
  B --> M[ProteinMPNN]
  B --> E[ESM-IF1]
  M --> S[Sequence provenance and overlap]
  E --> S
  I[FASTA or table] --> S
  S --> F[Distinct prediction inputs]
  J[AF3 input files] --> F
  F --> A[AlphaFold 3]
  X[Existing AF3 outputs] --> C[Sample-level assessment]
  A --> C
  F --> C
  C --> O[Structural metrics and provenance]
```

| Quantity | Definition | Interpretation |
| --- | --- | --- |
| Sequence overlap | Number of distinct design methods that produced the same prediction input | Agreement among design methods |
| Backbone recovery | Root-mean-square deviation (RMSD) of corresponding Cα atoms after rigid-body superposition, in ångströms (Å) | Structural deviation from the design target |
| Prediction confidence | pTM, ipTM for multichain inputs and mean Cα pLDDT | Confidence in the predicted structure or interface |

For each input, DesignChord summarizes confidence and RMSD by taking the median across samples within each seed, then the median across seeds. These measures characterize predicted structures. Establishing folding, stability, binding or biological activity requires experimental evidence.

## Installation and example analysis

The core package requires Python 3.10 or later on Linux or macOS. The example uses synthetic coordinates and confidence scores and runs offline on a CPU after installation.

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

The [installation guide](docs/install.md) covers virtual environments, offline installation and diagnostics for an existing AF3 installation.

The example contains five sequence proposals corresponding to three distinct prediction inputs. Two methods propose the same sequence for one input. The HTML report at `demo-run/run/report/index.html` summarizes all 12 synthetic samples.

## Sequence provenance and model agreement

```bash
designchord prepare -c examples/shared.json -o runs/first
cat runs/first/support.tsv
```

The [example table](examples/proposals.tsv) associates each `sequence` with a design `method` and record `id`. The optional `reference` column identifies the corresponding PDB or mmCIF structure.

For sequence-only inputs, an exact match requires identical sequences after case and whitespace normalization. For native AF3 inputs, the prediction context must also match. Each design method contributes at most once per input, regardless of the number of replicates or prediction seeds.

| Source records for an identical input | Distinct methods | Meets the default threshold |
| --- | ---: | --- |
| Three replicates from one design model | 1 | No |
| Two replicates from one model and one from a second model | 2 | Yes |
| One sequence evaluated across multiple AF3 seeds | 1 | No |

The method count describes overlap in the sampled sequences. Related models may share biases, and an empty intersection does not imply poor backbone recovery.

### Example configurations

| Configuration | Scope |
| --- | --- |
| [prepare.json](examples/prepare.json) | All distinct prediction inputs, the default selection |
| [shared.json](examples/shared.json) | Inputs proposed by at least two methods, with all proposals retained in the provenance table |
| [native.json](examples/native.json) | Existing protein-only AF3 inputs, including complexes |
| [design.json](examples/design.json) | External single-chain sequence design models |
| [design_cpu.json](examples/design_cpu.json) | [CPU integration test](docs/workflow.md#check-both-sequence-engines-on-a-cpu) for ProteinMPNN and ESM-IF1 |
| [af3.json](examples/af3.json) | A local AF3 installation |

## Structural assessment

For predictions generated externally from `runs/first/inputs/`, the collector associates each AF3 output directory with the original input and its references.

```bash
designchord collect -o runs/first --results /path/to/af3_outputs
```

The [local workflow](docs/workflow.md#running-predictions) combines preparation, AF3 prediction and result collection in a single run.

```bash
designchord run -c examples/af3.json -o runs/local
```

The [Nextflow workflow](main.nf) separates data preparation from inference. The following CPU test uses a simulated executable to check both stages and subsequent restart.

```bash
nextflow run main.nf --settings tests/offline.json --out runs/smoke
nextflow run main.nf --out runs/smoke
```

## Results and interpretation

Paths below are relative to the run directory.

| File | Contents |
| --- | --- |
| `origins.tsv` and `support.tsv` | All proposals and the number of contributing methods per input, including inputs excluded before prediction |
| `report/index.html` | Run summary, sample coverage and prediction confidence |
| `report/candidates.tsv` | Method labels, completion status and summary statistics for each prediction input |
| `report/samples.tsv` | Individual predictions indexed by job, seed and sample, with any validation errors |
| `report/recovery.tsv` and `report/origins.tsv` | Sample-level Cα RMSD and its summary for each proposal and reference |
| `report/shared.tsv` and `report/shared.fasta` | Complete results meeting the method threshold and their corresponding sequences |
| `report/retry.txt` | Identifiers of jobs with missing, incomplete or invalid results |

A *complete* result contains every expected sample and passes the file, identity and numerical checks. A *shared* result also meets the method threshold. Neither designation imposes a confidence or RMSD cutoff. The [methods guide](docs/workflow.md#reading-external-results) describes how these quantities are calculated.

For an NMR reference, the [ensemble comparison](docs/workflow.md#compare-a-prediction-with-an-nmr-ensemble) reports the distribution of Cα RMSD across conformers, providing a measure of sensitivity to the choice of reference.

## Reproducibility and software verification

The [verification suite](docs/verification.md) checks archived observations, provenance and numerical summaries independently of model execution. It requires only the Python standard library.

```bash
python3 scripts/reproduce_verification.py --out runs/verification-demo
```

As a check on hierarchical aggregation, the [ProteinGym analysis](examples/verification/proteingym/README.md) reproduces all 97 published summary statistics in the reference table within rounding tolerance. This comparison concerns numerical reproducibility alone.

The two synthetic examples illustrate a complete dataset and an archive with missing supporting documentation. `runs/verification-demo/replay.json` links to both reports. The [paired example](examples/verification/paired/task.json) includes a [summary table](examples/verification/paired/expected/summary.tsv) and [individual comparisons](examples/verification/paired/expected/comparisons.tsv).

### Test suite

```bash
python -m unittest discover -s tests -v
```

The default suite covers input parsing, provenance, hierarchical aggregation, structural alignment and recovery from interrupted runs. The [model integration test](docs/workflow.md#check-both-sequence-engines-on-a-cpu) is optional and requires locally installed models.

## Scope and attribution

DesignChord coordinates external programs. Its design interface supports unconditioned single-chain backbones and single-chain sequence design. The AF3 importer also accepts complexes containing unmodified protein chains. Model implementations, parameters, reference databases and site-specific configurations are distributed separately.

The modular architecture draws on [ProteinDJ](https://github.com/HardyLaboratory/proteindj) ([Silke et al., *Protein Science*, 2026](https://doi.org/10.1002/pro.70464)). DesignChord is an independent implementation. When reporting a study, cite the software and models used and observe the terms governing each package and its parameters.

[RFdiffusion](https://github.com/RosettaCommons/RFdiffusion) · [ProteinMPNN](https://github.com/dauparas/ProteinMPNN) · [ESM-IF1](https://github.com/facebookresearch/esm/tree/main/examples/inverse_folding) · [AlphaFold 3](https://github.com/google-deepmind/alphafold3) · [Nextflow](https://www.nextflow.io/)
