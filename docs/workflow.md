# Running DesignChord

[Overview](../README.md) · [Verify archived results](verification.md)

## Choose the right input

| Starting point | Configure | Behavior |
| --- | --- | --- |
| Model-specific FASTA files | One source per file, each with a `method` | Each record becomes a proposal. Use sampled sequences only. |
| CSV or TSV | `sequence` plus `method` in the table or source | Optional `id`, `description` and `reference`. The source method overrides the column. |
| ProteinDJ | Output root containing `results/all_designs.csv`, or the CSV file | Give the source a method label if needed. Fold-only rows without a sequence and sequence ID are skipped. Use single-chain sequence rows. |
| Native AF3 | One JSON file or a directory containing only AF3 JSON inputs | Preserves job names and seeds. Accepts protein-only jobs, including multiple chains. |
| Backbone PDB | A `design` block with one or more engines | Single-chain sequence samples retain their source backbone. |

Paths in a configuration are relative to that file. A reference named in a table is relative to the table. MSA and template paths inside a native JSON file are relative to that JSON file. The runner records absolute paths, so keep the run directory and its dependencies in place.

```json
{
  "sources": [
    {"path": "model_a.fasta", "method": "model_a"},
    {"path": "model_b.fasta", "method": "model_b"}
  ],
  "min_methods": 2,
  "shared_only": true,
  "af3": {"mode": "msa_free", "seeds": [7, 23], "samples": 2}
}
```

Names and method labels use letters, numbers, dots, underscores and hyphens, start with a letter or digit and are at most 120 characters. Method labels are lowercased. Give replicates of the same program the same label. A sequence may use the 20 standard one-letter amino acid codes and X. Do not include stop symbols, gaps or concatenated chains. For a multi-chain validation job, use native JSON.

## Proposal accounting

`prepare` writes the crosswalk in `origins.tsv` and the method counts in `support.tsv` before selecting inputs. The identity key covers the normalized AF3 input excluding the job name and includes hashes of referenced assets. A change in chain order, seed list, JSON version, MSA, template or path can create a distinct job. References are evaluation targets and do not change the AF3 input. If two proposed sequences share a job but have different reference files, the collector reports both comparisons.

Native job names must be unambiguous. The planner rejects identical native inputs under different names or one name attached to different jobs. A plain proposal matching a native input inherits its name. Unlabelled native jobs never add a design method.

`min_methods` defaults to 2. With `shared_only` enabled, only qualifying jobs appear in `inputs/`, `jobs.txt`, `jobs.tsv` and `candidates.fasta`. When no candidate qualifies, those outputs are empty and no AF3 job runs. With the default setting all distinct inputs are submitted. In either case `report/shared.tsv` requires complete output coverage.

Exact matches between unrelated sequence generators may be rare. Examine all proposals and their reference recovery if the intersection is empty. Sharing a backbone or agreeing at some positions does not count as an exact match.

## Optional design programs

See [design.json](../examples/design.json). Supply a single-chain PDB with the atoms required by both tools. The adapter reads ProteinMPNN's generated FASTA and skips the leading native record. It reads the sampled ESM-IF1 records from the specified output file. Each engine is checked for sample count and length. Raw program output and logs stay under `design/`.

To generate unconditioned backbones, the `design` object also accepts `rfdiffusion` with an executable argument array under `command`, an optional working directory `cwd`, and positive integers `length` and `count`. Supply at least one sequence engine. The backbone generator is recorded through its files and contributes no sequence vote.

Use each tool's own environment. The supplied examples expect absolute interpreter and checkout paths in `MPNN_PYTHON`, `MPNN_ROOT`, `ESM_PYTHON` and `ESM_ROOT`. The runner executes argument lists directly. Use `./` for scripts relative to the configuration, and use only trusted configurations and programs. Keep machine-specific settings in a file such as `examples/local.json`.

## Running predictions

AF3 is an external dependency. Follow its [installation instructions](https://github.com/google-deepmind/alphafold3), [input specification](https://github.com/google-deepmind/alphafold3/blob/main/docs/input.md) and [output specification](https://github.com/google-deepmind/alphafold3/blob/main/docs/output.md). Supply your own authorized installation and parameters. No download or model installation is performed by DesignChord.

| Field inside `af3` | Meaning |
| --- | --- |
| `command` | Array starting the local AF3 runner, with an optional `cwd`. Omit for import-only use. |
| `mode` | For plain sequences, `msa_free` explicitly sets empty MSAs and templates. `search` leaves them for the data pipeline. |
| `seeds` and `samples` | Distinct nonnegative seeds and the number of diffusion samples per seed. Defaults are `[1]` and `5`. |
| `model_dir` and `db_dir` | Existing model directory for inference and database directory for data preparation. |
| `recycles` | Optional positive integer. Omit to use the installed program's default. |
| `version_tag` | Your own identifier for the external code and weights. Update it when changing installations. |
| `extra_args` | Additional AF3 flags in `--flag=value` form. I/O, stage and sampling flags are managed by the runner. |

[af3.json](../examples/af3.json) uses the variables `AF3_PYTHON`, `AF3_ROOT`, `AF3_MODELS` and `AF3_DATABASES`. Set these before preparing that example, or remove `db_dir` for MSA-free use. Replace the example version tag. Keep any credentials out of the configuration. The plan and invocation logs contain paths, sequences and command arguments.

Native jobs use their own `modelSeeds`, chains and feature fields. The importer accepts the unmodified protein subset of AF3 dialect versions 1–4. Supply both MSA fields or omit both. Precomputed MSAs and a template list, including explicitly empty values, bypass the data pipeline. A raw native job with missing features requires data preparation. The installed AF3 version must also accept the supplied JSON. Modified residues, nucleic acids, ligands and explicit bonds are outside this version's scope.

### Split the work

```bash
designchord prepare -c examples/af3.json -o runs/split
designchord worker -o runs/split --stage features
designchord worker -o runs/split --stage inference
designchord collect -o runs/split
```

By default each worker processes all jobs serially. For parallel scheduling, pass one ID from `jobs.txt` with `--job`. Independent processes must share a filesystem supporting advisory locks and atomic renames. Run collection after the workers have finished. Each attempt writes an invocation record and log in `attempts/`. A successful retry archives the old result there. Existing validated results are reused.

### Nextflow

```bash
nextflow run main.nf --settings examples/af3.json --out runs/nf
nextflow run main.nf --out runs/nf
```

The second command reuses a prepared directory. Omit `--settings` on restart. Add `--retry` to replace invalid local results after successful validation. These processes recheck outputs on disk, so the workflow does not rely on Nextflow's task cache. The default executor is local, with one feature task and one inference task at a time.

For shared infrastructure use a separate site configuration with labels `dc_prepare`, `dc_features`, `dc_inference` and `dc_report`. All workers need the repository, the same run paths and a Python environment containing the dependencies. Allocate a GPU to inference and also to preparation if you enable GPU-based design. Assign devices through the scheduler. The wrapper does not request cluster resources itself.

## Reading external results

```bash
designchord prepare -c examples/native.json -o runs/import
designchord collect -o runs/import --results /path/to/predictions
```

Point `--results` at the parent of each job directory. The collector reads `JOB/seed-S_sample-I/`, with sample indices beginning at zero. It accepts prefixed AF3 files such as `JOB_seed-S_sample-I_model.cif` and `JOB_seed-S_sample-I_summary_confidences.json`, or their shorter names `model.cif` and `summary_confidences.json`. Either may end in `.zst`. The root-level winner is ignored. When present, the ranking CSV must contain exactly one row for every planned sample. The more precise CSV score breaks ties in rounded JSON scores.

The collector checks chain IDs, sequences, finite coordinates and confidence fields. It checks the AF3 data JSON's name, seeds and chains if present. DesignChord receipts identify the originating plan for managed outputs. External directories without receipts cannot prove which software, weights or feature files produced them.

| Measure | Calculation |
| --- | --- |
| `median_ptm`, `median_iptm`, `median_ca_plddt` | Median within each seed, then median across seeds. ipTM is blank for monomers. Cα pLDDT uses the mean of Cα B-factor values per sample. |
| `clash_fraction` | Fraction of samples flagged by AF3. |
| `best_score`, `best_model` | Highest AF3 ranking score within the same input. No global ranking across unrelated jobs. |
| `median_ca_rmsd_angstrom` | Cα RMSD after a proper Kabsch rotation, paired by residue order with equal lengths. Each reference is summarized separately. No sequence alignment or gap repair. |

Partial results remain in `report/samples.tsv`. Incomplete or inconsistent jobs have no reported winner, do not enter the shared set and are listed in `report/retry.txt`. Check `report/status.json` for the run counts and `synthetic` flag. The CLI exits with 0 on successful completion, 2 when collection found unfinished or invalid jobs, and 1 on execution or configuration failure.

Keep the whole run directory private unless you have reviewed the data and absolute paths it contains.

## Compare a prediction with an NMR ensemble

After installing DesignChord, run [the comparison script](../scripts/compare_ensemble.py) from the checkout. Pass one multi-model PDB or mmCIF as the reference, followed by one or more single-model predictions with distinct filenames. This step reads coordinates only. It does not run AF3 or change the consensus.

```bash
python scripts/compare_ensemble.py --ensemble reference.pdb --out runs/comparison model1.cif model2.cif
```

All reference models must contain the same single protein chain, residue IDs, order and identities. Each prediction may have a different sequence, but needs the same number of residues in corresponding order. The script pairs Cα atoms by position and applies a separate rigid fit to each reference. Check residue correspondence before interpreting the values. It does not align sequences or fill gaps.

Open `per_conformer.tsv` to see every distance in ångströms. In `summary.tsv`, `n` counts reference conformers, `nearest` is the one-based file position of the first closest conformer, and `min_A`, `median_A` and `max_A` describe the range and midpoint. Report the distribution alongside the distance to the original design backbone. Conformers from one NMR ensemble share experimental information.

## Check both sequence engines on a CPU

The [CPU example](../examples/design_cpu.json) runs ProteinMPNN and ESM-IF1 once on the same unmodified single-chain PDB. It uses a separate [IF1 command](../scripts/esm_if1_cpu.py) for the CPU implementation of fair-esm 2.0.0. The command loads an existing checkpoint and writes FASTA. It does not download weights or require a CUDA device. For a configuration copied into a different folder, update the relative script path.

1. Put your own backbone next to the example as `backbone.pdb` or edit the path in a private copy. Use a single conformer per PDB, with a unique chain identifier and complete N, Cα and C coordinates.
2. Point `MPNN_PYTHON` and `MPNN_ROOT` to your ProteinMPNN interpreter and checkout, including its standard weights. Set `ESM_PYTHON` and `ESM_IF1_CHECKPOINT` to the IF1 environment's Python and local `esm_if1_gvp4_t16_142M_UR50.pt`. Use absolute paths and only trusted checkpoints.
3. Run the example in a new directory and check the two sequence records and their source backbones.

```bash
CUDA_VISIBLE_DEVICES="" designchord prepare -c examples/design_cpu.json -o runs/cpu
cat runs/cpu/support.tsv
cat runs/cpu/origins.tsv
```

To repeat the integration check, set `DC_TEST_BACKBONE` to a single-chain test PDB and set the four model environment variables above. Run `python -m unittest discover -s tests -p test_installed_models.py -v`. This optional test executes both programs and checks whether their outputs were counted correctly. The default test suite skips it unless you explicitly provide a backbone.

The CPU adapter was tested with Python 3.12, PyTorch 2.6.0 CPU, fair-esm 2.0.0, NumPy 1.26.4, SciPy 1.14.1, Biotite 0.41.2, torch-geometric 2.6.1 and torch-scatter 2.1.2. Use builds compatible with your platform and PyTorch version. Keep these optional packages out of the core environment. The adapter expects the fair-esm 2.0.0 sampling signature. Pin the interpreter, libraries, weights and device as well as the seed for reproducibility.

Use a maintained PyTorch release when setting up a new environment. Some older installations expose only process-wide serialization helpers. On those builds the standalone adapter checks the original IF1 file's SHA-256 before loading it and restores the previous allowlist on exit. All paths use `weights_only=True`. If NumPy fails to import in the model process, check which interpreter and package directory it is using before changing any shared libraries.

A small test may have no exact sequence matches. Inspect the per-method FASTA files and coverage before interpreting an empty intersection. Replicate seeds, related checkpoints and alternative conformers are not additional design methods. This example only prepares inputs. Add the AF3 settings from your own configuration for experimental use.
