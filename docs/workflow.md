# Multi-model protein design workflow

[Overview](../README.md) · [Installation](install.md) · [Verification of archived results](verification.md)

## Benchmark coverage

The figure and table describe a completed benchmark. Each check mark identifies
one of the 14 combinations of model and design mode represented in the archive.

![The archived benchmark compares five models across four modes. The lower panel shows the two sets of scoring weights and the reported rankings.](assets/workflow.svg)

| Design mode | Models evaluated | Count |
| --- | --- | ---: |
| Fixed backbone | ProteinMPNN, ESM-IF1, ESM3, FAMPNN and RFD4-Proteina | 5 |
| Sequence constraints | ProteinMPNN, ESM-IF1, ESM3, FAMPNN and RFD4-Proteina | 5 |
| Side-chain constraints | FAMPNN and RFD4-Proteina | 2 |
| Partial backbone | ESM3 and RFD4-Proteina | 2 |

## Package coverage

The [generation example](../examples/generation.json) covers both sequence
generation interfaces in this release, ProteinMPNN and ESM-IF1. ESM3, FAMPNN
and RFD4-Proteina appear as sources of previously generated results. A source
label records provenance and does not imply that DesignChord ran the model.

The four design modes describe the archived experiments. The package does not
offer a four-mode generation workflow. Its [final evaluation](#final-evaluation-of-four-mode-archives)
is a separate analysis of completed archives.

## Input formats

DesignChord tracks three kinds of records throughout a protein design run. A **proposal** records a sequence and its source. A **prediction input** specifies the molecular system and prediction context. A **sample** is a single predicted structure associated with one input, random seed and sample index. Several proposals can map to one input, and each input can yield several samples.

| Source | Required information | Treatment of records |
| --- | --- | --- |
| Model-specific FASTA | A `method` label for each source file | Each sampled sequence constitutes one proposal. |
| CSV or TSV | `sequence` and a `method` label in the table or source definition | Optional fields include `id`, `description` and `reference`. The source label takes precedence over the table column. |
| ProteinDJ | The sequence CSV under `results/` or the ProteinDJ output directory | The importer accepts single-chain sequence records and skips structure-only rows lacking both a sequence and a sequence ID. The source can supply the method label. |
| Native AlphaFold 3 (AF3) | A JSON file or a directory of AF3 input files | Job names and seeds are preserved. Protein-only inputs may contain multiple chains. |
| Backbone coordinates | A single-chain PDB file and a [model configuration](../examples/generation.json) | Each sequence retains its association with the source backbone. |

Relative paths are resolved against the file that contains them. This convention applies to paths in the workflow configuration, reference structures in proposal tables and multiple sequence alignment (MSA) or template files in AF3 inputs. The run record stores absolute paths, so moving the run directory or its dependencies can invalidate those references.

```json
{
  "sources": [
    {"path": "model_a.fasta", "method": "model_a"},
    {"path": "model_b.fasta", "method": "model_b"}
  ],
  "min_methods": 2,
  "shared_only": true,
  "af3": {"mode": "msa_free"}
}
```

Names and method labels may contain up to 120 characters. They must begin with a letter or digit and may include periods, underscores and hyphens. Method labels are case-insensitive. Replicates from the same method share a label.

Sequence records accept the 20 standard one-letter amino acid codes and `X`. Stop symbols, alignment gaps and concatenated chains are unsupported. Native AF3 JSON preserves the chain boundaries of multichain inputs.

## Sequence provenance and method overlap

Before any selection, `prepare` records the mapping from proposals to inputs in `origins.tsv` and the contributing methods in `support.tsv`. Input identity depends on the normalized AF3 specification and the hashes of referenced files. The job name is excluded. Chain order, seeds, JSON version, alignments, templates and file paths can distinguish otherwise identical sequences.

A reference structure defines a comparison target and does not enter the prediction input. When two proposals share an AF3 input but specify different references, the report retains both structural comparisons.

Each native job name must identify a unique input. The planner rejects both conflicting uses of the same name and multiple names for an identical native input. A matching sequence record inherits the native job name. A native input without a method label contributes no additional method to the overlap count.

By default, all distinct inputs enter the prediction plan. The default threshold for reporting a shared input is two distinct methods (`min_methods = 2`). With `shared_only` enabled, the same threshold also determines which inputs appear in `inputs/`, `jobs.txt`, `jobs.tsv` and `candidates.fasta`. If none qualify, these outputs remain empty and no prediction is requested.

The final `report/shared.tsv` contains only inputs that meet the method threshold and have complete prediction records. This distinction matters when some predictions are missing or invalid.

Overlap requires an exact match. Methods that use the same backbone or agree at only a subset of residues can have no sequences in common. Each predicted structure can still be compared with its reference when no sequences overlap.

## Model settings

Sequence sampling and structure prediction have different units of replication. Each model generates a specified number of sequences per backbone. The structure predictor then generates a set of structures for each distinct prediction input. Multiple proposals can therefore contribute to the same set of predictions.

| Model | Parameter | DesignChord default | Interpretation |
| --- | --- | --- | --- |
| RFdiffusion | `generation.rfdiffusion.length`, `generation.rfdiffusion.count` | Both required if enabled | Residues per backbone and number of backbones, respectively |
| ProteinMPNN | `count` in the `proteinmpnn` entry | 1 | Sampled sequences per backbone, excluding the native sequence |
| ESM-IF1 | `count` in the `esm_if1` entry | 1 | Sampled sequences per backbone |
| AlphaFold 3 | `af3.seeds` | `[1, 2, 3, 4, 5]` | Random seed identifiers for inputs prepared from sequences |
| AlphaFold 3 | `af3.samples` | 5 | Diffusion samples per seed |
| AlphaFold 3 | `af3.recycles` | 10 | Recycling iterations during prediction |
| AlphaFold 3 | `af3.mode` | `msa_free` | Alignment and template handling for inputs prepared from sequences |

The [multi-model design example](../examples/generation.json) specifies two sequences per model per backbone. The [CPU integration test](../examples/generation_cpu.json) specifies one per model and sets the random seed to 7 for each sequence generation model. These seeds govern sequence generation and are independent of the seeds used for structure prediction. Other model-specific settings follow the external program and its version unless specified in its command.

### Sampling and reproducibility

The default prediction plan requests **25 structures per input** (5 seeds × 5 samples). Recycling refines a prediction internally and does not increase the sample count. The [native example](../examples/native_jobs/example.json) retains its two original seed identifiers, `[7, 23]`, giving 10 expected structures at five samples per seed.

DesignChord resolves the three sampling fields separately. Values in a run's `af3` section take precedence over user defaults, which in turn take precedence over the package defaults. Imported native jobs always retain their own `modelSeeds`. When importing existing predictions, use the sampling settings of the original analysis so that the expected coverage matches the archive.

An optional per-user file at `~/.config/designchord/af3-defaults.json` accepts a JSON object containing any subset of `seeds`, `samples` and `recycles` at the top level. When `XDG_CONFIG_HOME` specifies an absolute path, it replaces `~/.config`. For example, the following file specifies the package defaults explicitly.

```json
{
  "seeds": [1, 2, 3, 4, 5],
  "samples": 5,
  "recycles": 10
}
```

The preparation step records the resolved settings in `plan.json`. Each job's `seeds` field contains its seed list, and `jobs.tsv` reports the expected number of structures for that job. The command line and HTML report summarize the planned settings, showing a range when seed counts vary among inputs. For external results, this summary describes the analysis plan and cannot establish which settings produced the archived structures.

Changes to a configuration file apply only to new plans. To reproduce an analysis, retain the original configuration, the plan and the versions of the external programs and model parameters.

## External sequence generation models

The [design configuration](../examples/generation.json) pairs a single-chain backbone with the sequence design models to run. In the ProteinMPNN FASTA output, the first record represents the native sequence and is excluded from the model outputs used for comparison. The ESM-IF1 adapter reads the sampled records from its output file. DesignChord checks the number and length of sequences from each model and retains the original output and logs under `generation/`.

For unconditioned backbone generation, the optional `generation.rfdiffusion` entry records the executable argument list (`command`), optional working directory (`cwd`), backbone length (`length`) and number of backbones (`count`). Both counts must be positive integers. The comparison requires at least one sequence generation model. A backbone generator contributes to structural provenance and is excluded from the sequence method count.

Each model uses its own environment. The example refers to the interpreters and source directories through `MPNN_PYTHON`, `MPNN_ROOT`, `ESM_PYTHON` and `ESM_ROOT`. These variables contain absolute paths. The runner executes argument lists directly and resolves script paths beginning with `./` relative to the configuration. Use trusted configurations and programs, and keep site-specific settings in a private file such as `examples/local.json`.

## Running predictions

AF3 runs in a separate installation with its own model parameters. DesignChord relies on the upstream [installation instructions](https://github.com/google-deepmind/alphafold3), [input specification](https://github.com/google-deepmind/alphafold3/blob/main/docs/input.md) and [output specification](https://github.com/google-deepmind/alphafold3/blob/main/docs/output.md). The package does not distribute or download AF3 or its parameters.

| Field in `af3` | Definition |
| --- | --- |
| `command` | Argument list for the local AF3 executable, with an optional working directory (`cwd`). External imports do not require this field. |
| `mode` | For sequence records, the default `msa_free` mode specifies empty alignments and templates. In `search` mode the data pipeline supplies these features. |
| `seeds` and `samples` | A list of distinct, unsigned 32-bit seed identifiers and a positive integer specifying the number of diffusion samples per seed. See [model settings](#model-settings) for defaults. |
| `model_dir` and `db_dir` | Directories containing the model parameters and reference databases, respectively. |
| `recycles` | A positive integer specifying the number of recycling iterations. DesignChord passes this value explicitly during inference. |
| `version_tag` | User-defined identifier for the external software and model parameters. |
| `extra_args` | Additional AF3 options in `--flag=value` form. DesignChord manages input, output, stage selection and sampling arguments. |

The [AF3 example](../examples/af3.json) uses `AF3_PYTHON`, `AF3_ROOT`, `AF3_MODELS` and `AF3_DATABASES`. These variables are resolved during preparation. The `db_dir` field is optional for MSA-free inputs. Replace the example version tag with an identifier for the installation used in the study. Plans and invocation logs contain paths, sequences and command arguments. Exclude credentials from the configuration.

Native jobs retain their original `modelSeeds`, chain definitions and feature fields. The importer covers unmodified proteins in versions 1–4 of the AF3 input dialect. Both MSA fields must be present or both absent. Precomputed alignments and a template list, including explicitly empty entries, bypass data preparation. Inputs with missing features require the data pipeline.

Compatibility also depends on the installed AF3 version. Modified residues, nucleic acids, ligands and explicit bonds fall outside the supported input set.

### Execution stages and provenance

```bash
designchord prepare -c examples/af3.json -o runs/split
designchord worker -o runs/split --stage features
designchord worker -o runs/split --stage inference
designchord collect -o runs/split
```

A worker processes jobs sequentially by default. The `--job` option restricts it to a single identifier from `jobs.txt`. Concurrent workers require a shared filesystem that supports advisory locks and atomic renames. Collection follows completion of the workers.

The `attempts/` directory preserves the invocation record and log for each attempt. A successful retry archives the preceding result. Subsequent runs reuse results that pass validation.

### Nextflow

```bash
nextflow run main.nf --settings examples/af3.json --out runs/nf
nextflow run main.nf --out runs/nf
```

The second invocation resumes a prepared run without `--settings`. With `--retry`, a replacement supersedes an invalid result only after passing validation. Each process checks the files on disk independently of the Nextflow task cache. The default local executor permits one feature task and one inference task at a time.

Site-specific Nextflow configurations use the labels `dc_prepare`, `dc_features`, `dc_inference` and `dc_report`. Workers share the repository, run paths and Python dependencies. The site scheduler controls resource allocation, including GPUs for inference and any sequence generation model that requires a GPU.

## Reading external results

```bash
designchord prepare -c examples/native.json -o runs/import
designchord collect -o runs/import --results /path/to/predictions
```

The `--results` directory contains one subdirectory per job. The collector reads individual samples from `JOB/seed-S_sample-I/`, where `I` is zero-based. Supported names include `JOB_seed-S_sample-I_model.cif` and `JOB_seed-S_sample-I_summary_confidences.json`, as well as `model.cif` and `summary_confidences.json`. Both file types may be compressed with Zstandard (`.zst`).

The analysis uses the full set of planned samples and ignores the top-ranked structure in the job root. When present, the ranking CSV must contain one record per planned sample. Its higher-precision scores resolve ties introduced by rounding in the JSON summaries.

Validation covers chain identifiers, sequences, finite coordinates and confidence fields. When the AF3 data JSON is available, its job name, seeds and chains are also checked. For managed runs, the execution record links each output to its original plan. External files without that record cannot establish which software version, parameters or input features produced the predictions.

### Structural metrics and aggregation

| Field | Calculation and reporting unit |
| --- | --- |
| `median_ptm`, `median_iptm`, `median_ca_plddt` | Median across samples within each seed, followed by the median across seeds. The sample-level Cα pLDDT is the arithmetic mean of the confidence values stored in the Cα B-factor field. Monomeric inputs have no ipTM value. |
| `clash_fraction` | Proportion of samples flagged for clashes by AF3. |
| `best_score`, `best_model` | Highest AF3 ranking score and the corresponding structure for a given input. Ranking is confined to samples from that input. |
| `median_ca_rmsd_angstrom` | Median of the per-seed median Cα RMSD values (Å) for each reference. Coordinates are superposed by a proper Kabsch rotation. Residues are paired in chain order and require equal lengths. The comparison assumes positional correspondence without sequence alignment or gap repair. |

Sample records remain available in `report/samples.tsv` when a job is incomplete or inconsistent. Such jobs have no top-ranked structure in the summary, are excluded from the shared set and appear in `report/retry.txt`. The run counts and the `synthetic` indicator are available in `report/status.json`.

| Exit code | Meaning |
| ---: | --- |
| 0 | All planned jobs passed validation. |
| 1 | Execution or configuration error. |
| 2 | One or more jobs were unfinished or invalid at collection. |

Run directories may contain unpublished sequences, absolute paths and configuration details. Review these records before sharing them.

## Final evaluation of four-mode archives

[Step 005](../designchord/benchmark_final_evaluation/README.md) uses the
benchmark's task manifests, component tables and archived AF3 predictions.
The [scoring weights](../designchord/benchmark_final_evaluation/README.md#scoring-weights)
are the same for fixed backbone, sequence constraints and side-chain constraints.
Partial backbone also includes two free-region terms and refolding consistency.

`Score` is the weighted sum of component scores on a 0–100 scale. `Rank`
starts over for each mode, sample and condition. When several models propose
the same sequence, the displayed table keeps its highest-scoring representative
and lists all contributing models. Model means include every original candidate.
The `best_score` above is AF3's ranking score for a structure sample within
a single prediction input.

## Biophysical evidence

Backbone recovery quantifies structural agreement. Experimental characterization addresses additional properties that a structural comparison alone cannot establish. For example, a [retrospective analysis of 614 computationally generated proteins](https://pmc.ncbi.nlm.nih.gov/articles/PMC12817478/) identified insolubility and aggregation as major sources of experimental failure. Some soluble monomers also lacked the intended secondary structure.

DesignChord records five endpoints separately. **Solubility** refers to the amount of protein in solution under stated conditions. **Soluble expression** describes the outcome of a particular expression system and assay. The [distinction matters when interpreting prediction scores](https://doi.org/10.1093/bioinformatics/btaa1102). **Aggregation**, **thermal stability** and **oligomeric state** provide additional evidence about the material under study. The expected oligomeric state depends on the biological system.

### Observation table

The `--biophysics` option imports existing records during collection. It can accompany `--results` for archived structures. Collection performs no new property predictions and leaves all structural summaries, method counts and inclusion criteria unchanged.

```bash
designchord demo -o runs/evidence-demo
designchord collect -o runs/evidence-demo/run --biophysics examples/biophysics.tsv
```

The [synthetic example](../examples/biophysics.tsv) contains six records for three inputs. Two replicate solubility measurements and a predicted score refer to one input. The coverage table counts that input once under **Both**. The measured value of zero for soluble expression counts as an observation. Thermal stability remains unreported for all three inputs.

Supply a UTF-8, tab-delimited file with the following eight columns. Column order is flexible. Each row describes one observation.

| Field | Meaning |
| --- | --- |
| `job` | Exact input identifier from `jobs.tsv`. An input can represent several sequence proposals. |
| `property` | One of `solubility`, `soluble_expression`, `aggregation`, `thermal_stability` or `oligomeric_state`. |
| `evidence` | `measured` for an experimental observation or `predicted` for a previously computed estimate. |
| `value` | A finite number, a one-sided bound with a leading `<`, `>`, `≤` or `≥`, or a text label for a categorical result. Omit the entire row for an unavailable observation. |
| `unit` | Reported physical unit, `score` for a model-specific scale or `category` for a text label. |
| `context` | Experimental conditions, expression system or the scope of a prediction. Identify the construct or chain if the input contains multiple components. |
| `source` | Traceable assay record, publication reference or model name and version. |
| `replicate` | Identifier for a distinct observation within a given input, property, evidence type, context and source. |

An assay that reports an aggregation onset above the upper limit of 90 °C contributes one observation with value `>90` and unit `°C`. The inequality is preserved. The observation contributes to coverage, but its exact onset temperature remains unknown.

The importer rejects unknown inputs, duplicate observation identifiers and incomplete records before replacing the previous report. Keep the source file outside the report directory. Supply it on each collection that should include these observations. Collecting without the option clears earlier annotations from the regenerated report and leaves the original source file intact.

### Independent review of an archive

The `evidence` command requires only the Python standard library. An input directory must contain exactly one registry named `jobs.tsv` or `mapping.tsv`. A registry file can also be supplied directly. Each row must contain a unique `job` identifier. The optional `candidate` column provides a second unique label. The report retains all registered inputs, including those with no structure or observation.

```bash
python -m designchord evidence --input runs/evidence-demo/run \
    --biophysics examples/biophysics.tsv -o runs/independent-review
```

Without an explicit observation file, the command reads `biophysics.tsv` beside the registry if present. This convention keeps the source separate from earlier generated reports. With no observation table, the report records all endpoints as unreported. A new destination prevents replacement of previous results. Supply `--synthetic` for simulated data. The command also recognizes the demonstration flag in a plan adjacent to `jobs.tsv`.

| Output | Interpretation |
| --- | --- |
| `index.html` | Separate sections for reported model predictions, experimental results and coverage by input. The model scope is supplied by the source. Its applicability has not been independently established. |
| `predictions.tsv` and `measurements.tsv` | Separate subsets of the original observations with source, context, scale and replicate labels. |
| `biophysics_by_input.tsv` | Counts of each evidence type for every combination of input and endpoint. Zero counts indicate an absence of records. |
| `status.json` | Registry and observation digests, synthetic status, coverage and the number of model invocations, which is always zero for this command. |

The final reporting stages of `run` and `collect` accept the same explicit `--biophysics` table. Each writes the detailed view to `report/biophysics.html` and links it from the structural summary. No model is fitted or evaluated by the evidence reporter.

### Interpretation of coverage

In `report/biophysics.tsv`, individual values retain their units, context, source and replicate identifiers. The HTML report and `report/biophysics_coverage.tsv` give mutually exclusive counts of inputs with measurements alone, predictions alone, both, or neither. The denominator includes all planned inputs, including those with incomplete structural results. The source file's SHA-256 digest is recorded in `report/status.json` under `biophysics.source_sha256`.

**Both** indicates that both forms of evidence exist. They may refer to different conditions or scales. Coverage alone says nothing about agreement or predictive accuracy. The report keeps these outcomes separate and assigns no composite score. A claim of improved prediction requires independent experimental outcomes and a comparison against the same structural baseline on the same held-out inputs.

## Compare a prediction with an NMR ensemble

The [ensemble comparison](../scripts/compare_ensemble.py) quantifies sensitivity to the choice of reference conformer. It accepts one multi-model PDB or mmCIF reference and one or more single-model predictions with distinct filenames. The analysis uses existing coordinates and leaves method counts unchanged.

```bash
python scripts/compare_ensemble.py --ensemble reference.pdb --out runs/comparison model1.cif model2.cif
```

All reference conformers must contain the same protein chain with consistent residue identifiers, order and amino acid identities. A prediction may differ in sequence, provided its residues correspond in number and order. Each conformer undergoes a separate rigid-body fit using corresponding Cα atoms. Positional correspondence must be established before interpreting RMSD values.

`per_conformer.tsv` reports Cα RMSD in ångströms for each conformer. In `summary.tsv`, `n` is the number of reference conformers, `nearest` is the one-based index of the first conformer at the minimum RMSD, and `min_A`, `median_A` and `max_A` summarize the distribution.

For an NMR ensemble, report the distribution alongside the RMSD to the original reference backbone. Conformers from a common ensemble share experimental restraints and should not be counted as independent experimental replicates.

## Check both sequence engines on a CPU

The [CPU integration test](../examples/generation_cpu.json) uses a common single-chain PDB for ProteinMPNN and ESM-IF1. The [ESM-IF1 adapter](../scripts/esm_if1_cpu.py) targets fair-esm 2.0.0 and writes FASTA records from a local checkpoint. It requires neither a CUDA device nor a parameter download. A relocated configuration must retain a valid relative path to the adapter.

1. Put your own backbone next to the example as `backbone.pdb` or edit the path in a private copy. Use a single conformer per PDB, with a unique chain identifier and complete N, Cα and C coordinates.
2. Point `MPNN_PYTHON` and `MPNN_ROOT` to your ProteinMPNN interpreter and checkout, including its standard weights. Set `ESM_PYTHON` and `ESM_IF1_CHECKPOINT` to the IF1 environment's Python and local `esm_if1_gvp4_t16_142M_UR50.pt`. Use absolute paths and only trusted checkpoints.
3. Run the example in a new directory and check the two sequence records and their source backbones.

```bash
CUDA_VISIBLE_DEVICES="" designchord prepare -c examples/generation_cpu.json -o runs/cpu
cat runs/cpu/support.tsv
cat runs/cpu/origins.tsv
```

The optional integration test uses `DC_TEST_BACKBONE` and the four model environment variables above. The command `python -m unittest discover -s tests -p test_installed_models.py -v` checks how DesignChord accounts for the outputs of both programs. The default suite skips this test unless a backbone is supplied.

The tested CPU environment comprised Python 3.12, PyTorch 2.6.0 CPU, fair-esm 2.0.0, NumPy 1.26.4, SciPy 1.14.1, Biotite 0.41.2, torch-geometric 2.6.1 and torch-scatter 2.1.2. These dependencies belong to the model environment. Reproducible reporting includes the interpreter, libraries, checkpoint, device and random seed.

Use a maintained PyTorch release when setting up a new environment. Some older installations expose only process-wide serialization helpers. On those builds the standalone adapter checks the original IF1 file's SHA-256 before loading it and restores the previous allowlist on exit. All paths use `weights_only=True`. If NumPy fails to import in the model process, check which interpreter and package directory it is using before changing any shared libraries.

This example evaluates software integration and sequence provenance. Exact overlap can be absent in a small sample. Additional random seeds, related checkpoints and alternative conformers do not constitute distinct sequence generation models. The test ends at input preparation and provides no structural assessment.
