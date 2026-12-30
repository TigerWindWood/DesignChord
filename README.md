# DesignChord

**Test and compare protein sequence generation models.**

DesignChord can run external models on the same protein backbone or compare saved outputs. It tracks which model produced each sequence and keeps any reference structures linked to that record.

- **How do the outputs differ?** Compare amino acid frequencies and sequence lengths across models.
- **Which outputs recur across models?** Check for identical sequences under the same prediction conditions. Repeats with the same source label count once toward overlap.
- **How closely do predicted structures match the reference?** When predictions are available, compare each one with its reference and report prediction confidence separately.

[中文简介](docs/zh.md) · [Installation](docs/install.md) · [Methods and configuration](docs/workflow.md) · [Example inputs](examples/) · [Reproducibility](docs/verification.md)

## Generated sequence composition

When generated sequences have source labels, the main report links to
English and Chinese heatmaps. Each labelled record counts once, including
repeats and proposals outside the selected set. The denominator for each
source is its total number of standard residues. The pooled column uses
all standard residues across sources. Reference structures, imported
controls and repeated structure samples do not contribute.

The full archive in the run directory records `kind` in `origins.tsv`.
Only `generated` rows enter the automatic report. The built-in offline demo
uses fixed proposals in their place and labels the report synthetic.
With no labelled generated rows or no provenance in an older archive,
`report/status.json` records that composition is unavailable. The separate
archive command below can summarize explicitly supplied historical outputs.

## Evaluating previously recorded results

The [four-mode benchmark](designchord/benchmark_final_evaluation/README.md) has
a separate final scoring step for completed single-chain archives with 18 common
core sites. It checks the original scores, reads saved AF3 structures and
reports ranks within each sample and condition. The workbook includes model
means calculated from all candidates, including repeated sequences.

Install the [evaluation extra](docs/install.md#optional-final-evaluation) first.
From the benchmark project root, run the following commands on a CPU node.
This step requires the four `Log/<mode>/` archives. A standard `collect`
report alone lacks the scoring components.

```bash
designchord final score --check
designchord final score --workers 4
designchord final verify --dir final_evaluation
```

### Composition and other archive reports

The offline composition report summarizes all 20 standard amino acids and
lengths by source and across the archive. Supply an existing run directory
containing `origins.tsv` and `support.tsv`, or a TSV or CSV with `method` and
`sequence` columns. The example uses the repository's synthetic table.

```bash
python -m designchord composition --input examples/proposals.tsv --synthetic --lang zh -o runs/composition
```

Open `index.html` in the output directory. Each labelled proposal counts once,
including repeats and records outside the selected prediction set. Length sums
all chains in a record. Frequencies pool standard residues, so longer records
contribute more observations. Unknown residues (`X`) count toward length only.
The output includes `composition.tsv`, `lengths.tsv` and `summary.json`.

To summarize a reference structure, pass a single-model `.pdb`, `.cif`,
`.mmcif` or `.cif.zst` file to `composition --input`. This read-only mode
labels the report `REFERENCE`. It counts observed amino acids across named
chains and records each chain's length in `lengths.tsv`. The reader requires
a Cα atom for each recognized amino acid. Missing residues listed only in
SEQRES are excluded. Codes outside the standard 20 count toward length only.
Reference reports contain no proposal counts or comparisons between methods.

The [retrospective assessment](docs/assessment.md) compares masked forecasts with matched observations across five endpoints. The first example uses synthetic values. The second recalculates published accuracy values for soluble expression on a single test set. Both run offline from a source checkout with Python 3.10 or later.

```bash
python -m designchord assess --demo -o runs/assessment-demo
python -m scripts.assess_controls -o runs/published-expression
```

The tables distinguish available observations, paired coverage and error. Missing comparisons remain undefined. These commands do not generate property predictions.

The [site consensus report](docs/site-consensus.md) shows how many archived sites have
full agreement, definite disagreement or uncertain status. It reads anonymous counts
grouped by method coverage and produces a self-contained HTML chart, JSON and TSV.

```bash
python -m designchord site-consensus --methods 4 --synthetic \
  --input examples/verification/site_consensus/mixed.tsv -o runs/site-report
```

The [consensus and uncertainty report](docs/consensus.md) compares repeatability
within each model with agreement between models using archived κ means and
standard deviations. Try a four-model synthetic example or a published
question-answering example. Add `--lang zh` for Chinese.

```bash
python -m designchord consensus --synthetic -o runs/consensus-synthetic
python -m designchord consensus --demo -o runs/consensus-published
```

## Comparing model outputs

```mermaid
flowchart TD
  B[Reference backbones] --> D[Sequence outputs from each model]
  D --> S[Sequence provenance and overlap]
  I[Imported sequence proposals] --> S
  S --> F[Distinct prediction inputs]
  F --> A[Structure prediction]
  A --> C[Structural assessment]
  X[Previously predicted structures] --> C
  B --> R[Backbone recovery]
  C --> R
  C --> P[Prediction confidence]
```

| Quantity | Definition | Interpretation |
| --- | --- | --- |
| Sequence overlap | Number of distinct source labels for the same prediction input | Recurrence across sources, independent of repeat counts |
| Backbone recovery | Root-mean-square deviation (RMSD) of corresponding Cα atoms after rigid-body superposition, in ångströms (Å) | Structural deviation from the reference backbone |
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

The [installation guide](docs/install.md) covers virtual environments, offline installation and diagnostic checks for external software.

The example contains five sequence proposals corresponding to three distinct prediction inputs. Two methods propose the same sequence for one input. The HTML report at `demo-run/run/report/index.html` summarizes all 12 synthetic samples.

## Sequence provenance and model agreement

```bash
designchord prepare -c examples/shared.json -o runs/first
cat runs/first/support.tsv
```

The [example table](examples/proposals.tsv) associates each `sequence` with a source label (`method`) and record identifier (`id`). The optional `reference` column identifies the corresponding PDB or mmCIF structure.

For sequence-only inputs, an exact match requires identical sequences after case and whitespace normalization. For imported prediction inputs, the prediction context must also match. Each distinct `method` label counts once per input. Use one label per model across replicates. Different labels alone do not establish model independence.

| Source records for an identical input | Distinct methods | Meets the default threshold |
| --- | ---: | --- |
| Three replicates from one model | 1 | No |
| Two replicates from one model and one from a second model | 2 | Yes |
| One sequence evaluated across multiple random seeds | 1 | No |

The method count describes overlap in the sampled sequences. Related models may share biases, and an empty intersection does not imply poor backbone recovery.

### Example configurations

The [model settings](docs/workflow.md#model-settings) distinguish the number of sequences proposed per backbone from the number of structures predicted per sequence. By default, AlphaFold 3 (AF3) receives five random seeds and generates five samples per seed with ten recycles, for a total of **25 predicted structures per input**. Imported AF3 jobs retain their original seeds.

| Configuration | Scope |
| --- | --- |
| [prepare.json](examples/prepare.json) | All distinct prediction inputs, the default selection |
| [shared.json](examples/shared.json) | Inputs proposed by at least two methods, with all proposals retained in the provenance table |
| [native.json](examples/native.json) | Existing protein-only AF3 inputs, including complexes |
| [Model comparison](examples/generation.json) | Compare outputs from external sequence generation models |
| [CPU test configuration](examples/generation_cpu.json) | [CPU integration test](docs/workflow.md#check-both-sequence-engines-on-a-cpu) for ProteinMPNN and ESM-IF1 |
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
| `plan.json` and `jobs.tsv` | Resolved prediction settings, seed identifiers and expected sample counts for each job |
| `origins.tsv` and `support.tsv` | All proposals and the number of contributing methods per input, including inputs excluded before prediction |
| `report/index.html` | Run summary, sample coverage, prediction confidence and links to available composition reports |
| `report/composition/index.html` and `report/composition/zh.html` | English and Chinese heatmaps for labelled generated sequences |
| `report/composition/composition.tsv`, `report/composition/lengths.tsv` and `report/composition/summary.json` | Counts, frequencies, length distributions and input digests |
| `report/candidates.tsv` | Method labels, completion status and summary statistics for each prediction input |
| `report/samples.tsv` | Individual predictions indexed by job, seed and sample, with any validation errors |
| `report/recovery.tsv` and `report/origins.tsv` | Sample-level Cα RMSD and its summary for each proposal and reference |
| `report/shared.tsv` and `report/shared.fasta` | Complete results meeting the method threshold and their corresponding sequences |
| `report/biophysics.tsv` and `report/biophysics_coverage.tsv` | Reported measurements and predictions, with the number of inputs assessed for each property |
| `report/retry.txt` | Identifiers of jobs with missing, incomplete or invalid results |

A *complete* result contains every expected sample and passes the file, identity and numerical checks. A *shared* result also meets the method threshold. Both labels are independent of confidence and RMSD. The [methods guide](docs/workflow.md#reading-external-results) describes how these quantities are calculated.

For an NMR reference, the [ensemble comparison](docs/workflow.md#compare-a-prediction-with-an-nmr-ensemble) reports the distribution of Cα RMSD across conformers, providing a measure of sensitivity to the choice of reference.

### Biophysical evidence

A close structural match leaves several experimental questions open. Does the protein remain soluble under the conditions of interest? Does it form the intended oligomeric state? The [biophysical evidence report](docs/workflow.md#biophysical-evidence) distinguishes measurements from predictions for each property. It also identifies gaps in coverage.

The optional [example table](examples/biophysics.tsv) contains synthetic observations for the offline demonstration. Importing this table updates the report without rerunning the models.

```bash
designchord collect -o demo-run/run --biophysics examples/biophysics.tsv
```

To inspect archived observations independently of the structures, supply a registry of inputs and a new output directory. The [archive report](docs/workflow.md#independent-review-of-an-archive) separates prediction values and model scope from experimental values and assay conditions. It retains unreported endpoints in the denominator.

```bash
designchord evidence --input demo-run/run --biophysics examples/biophysics.tsv -o demo-evidence
```

## Reproducibility and software verification

The [ensemble panel](examples/verification/ensembles/) checks Cα superposition against a second numerical implementation using eight deposited NMR ensembles and four single-model controls.

The [verification suite](docs/verification.md) checks archived observations, provenance and numerical summaries independently of model execution. It requires only the Python standard library.

```bash
python3 scripts/reproduce_verification.py --out runs/verification-demo
```

As a check on hierarchical aggregation, the [ProteinGym analysis](examples/verification/proteingym/README.md) reproduces all 97 published summary statistics in the reference table within rounding tolerance. This comparison concerns numerical reproducibility alone.

The two synthetic examples illustrate a complete dataset and an archive with missing supporting documentation. `runs/verification-demo/replay.json` links to both reports. The [paired example](examples/verification/paired/task.json) includes a [summary table](examples/verification/paired/expected/summary.tsv) and [individual comparisons](examples/verification/paired/expected/comparisons.tsv).

### Link to the exact source version

Run `python3 scripts/source_link.py REVISION` to print a permanent link to a DesignChord
source snapshot. Use the commit you ran, for example
`python3 scripts/source_link.py 4aeb72c833`. The script resolves a commit, tag or branch
through the public GitHub API. A branch name refers to its tip at lookup time. The link
does not include local changes.

On a machine without network access, run the following in a DesignChord checkout.

```sh
python3 scripts/source_link.py --offline "$(git rev-parse --verify HEAD)"
```

Offline mode accepts only a full 40-character commit ID. It formats the link without
contacting GitHub. Check that the commit is published before citing it.

### Release validation

Run the [combined verification procedure](docs/verification.md#release-validation) from a source checkout. It records passing, failing and skipped tests separately. The [experimental archives](examples/verification/biophysics/) and the [NMR panel](examples/verification/ensembles/) are optional independent checks.

```bash
python -m scripts.validate_release --out runs/validation
```

### Test suite

Run `python scripts/check_doc_links.py` to check local links and section references in
the README, guides and example READMEs without network access.

Run the unit tests from the repository root.

```bash
python -m unittest discover -s tests -v
```

The default suite covers input parsing, provenance, hierarchical aggregation, structural alignment and recovery from interrupted runs. The [model integration test](docs/workflow.md#check-both-sequence-engines-on-a-cpu) is optional and requires locally installed models.

## Scope and attribution

DesignChord tests external sequence generation models on single-chain backbones. A backbone can come from a supplied structure or an external generator. The AF3 importer also accepts complexes containing unmodified protein chains. Model implementations, parameters, reference databases and site-specific configurations are distributed separately.

For the software citation, use GitHub’s **Cite this repository** menu or the
[citation metadata](CITATION.cff). Include a [permanent source link](#link-to-the-exact-source-version)
for the revision you used.

When reporting a study, cite the software and models used and observe the terms governing each package and its parameters.

[RFdiffusion](https://github.com/RosettaCommons/RFdiffusion) · [ProteinMPNN](https://github.com/dauparas/ProteinMPNN) · [ESM-IF1](https://github.com/facebookresearch/esm/tree/main/examples/inverse_folding) · [AlphaFold 3](https://github.com/google-deepmind/alphafold3) · [Nextflow](https://www.nextflow.io/)
