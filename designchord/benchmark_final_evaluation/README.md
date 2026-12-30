# Final evaluation of four-mode benchmarks

Step 005 recalculates scores from completed benchmark archives on a CPU.
The model names and design modes describe the [archived study](../../docs/workflow.md#benchmark-coverage).
This step does not run sequence generation, AlphaFold 3 (AF3) or ProtTimbre.

The evaluator checks the original component weights and scores, fills in
missing core geometry from saved AF3 structures and writes a new results
directory. The original archives stay intact.

The protocol covers **single chains with 18 common core sites**. The
sequence-conditioned plan supplies their identities for each reference.
The score is a heuristic for comparing candidates within a mode, sample and
condition. Experimental validation is still needed to establish protein
properties and activity.

## Required archive

The archive contains previously computed generation, AF3 and ProtTimbre
summaries for all four modes. A standard DesignChord `collect` report or an
AF3 output directory alone lacks the original score components.

| Mode directory | Benchmark condition |
| --- | --- |
| `fixed_backbone` | Fixed backbone |
| `sequence_conditioned` | Sequence constraints |
| `sidechain_conditioned` | Side-chain constraints |
| `partial_backbone` | Partial backbone |

For each mode the scorer reads the following files relative to the project root.

| Path | Contents |
| --- | --- |
| `Log/<mode>/run.json` | Run configuration and task identifiers |
| `Log/<mode>/summary/candidate_metrics_full.tsv` | One row per task, including the original score and global AF3 metrics |
| `Log/<mode>/summary/candidate_score_components.tsv` | Original utilities and effective weights keyed by task and component |

The scorer locates `AF3/<batch>/plan.json` under the configured output
directory, `Result/<mode>` or `Log/<mode>`. Keep the reference files recorded
in the plans accessible. The sequence-conditioned plan defines the shared
sites. Partial backbone requires archived model CIF files and summary
confidence JSON files under `result/<name>/` beside the plan. Fixed backbone
also needs these files when its archived core geometry is incomplete.
The reader accepts plain, gzip, xz and Zstandard files.

Use `--summary MODE=DIR` for a relocated summary. If several AF3 batches
match, select the corresponding plan with `--sequence-plan`, `--partial-plan`
or `--fixed-plan` on the score command. Task IDs must match the manifest.
Each reference is matched by sample ID and file digest.

## Run locally

[Install the evaluation extra](../../docs/install.md#optional-final-evaluation).
Run these commands from the benchmark project root with a fresh output path.

```bash
designchord final score --check
designchord final score --workers 4
designchord final verify --dir final_evaluation
```

The preflight checks all original scores and reads a representative structure
per sample and model for each mode requiring geometry calculations. It leaves
the output directory uncreated. The full run checks the remaining structures.
Set `--workers` to fit the CPU allocation. For a different location, pass
`--root PROJECT` and `--output NEW_DIR` to the scorer, then use the resulting
directory path with `verify --dir`.

## Submit a CPU job on a DSUB cluster

Use this route as an alternative to local scoring. Run the submission command
once from the benchmark root. The wrapper checks the archives, writes the
job script and submits it to the scheduler.

```bash
designchord final submit --workers 10 --mem 16000
```

The account comes from the partial-backbone run configuration unless
`--account` is given. The defaults produce `final_evaluation_cpu.dsub`
and `final_evaluation_cpu.dsub.submit.json`. Use `--job` to select another
script path. Keep the Python environment, script paths and archives accessible
on the compute node.

To review a script before submitting, run the following sequence instead.
The first command only prepares the job. Run the last command once after
reviewing the file.

```bash
designchord final submit --prepare-only --workers 10 --mem 16000
cat final_evaluation_cpu.dsub
dsub -s final_evaluation_cpu.dsub
```

Only the automatic submission wrapper writes a receipt. A job ID confirms
submission. Check `djob` and the logs under `Log/reweight_cpu/` for completion.
If the receipt says `SUBMITTING` or `UNCONFIRMED`, check the scheduler before
any retry. Use fresh output and job paths for an independent run. After a
successful job, run `designchord final verify --dir final_evaluation`.

## Scoring weights

| Component | Fixed backbone | Sequence constraints | Side-chain constraints | Partial backbone |
| --- | ---: | ---: | ---: | ---: |
| Global AF3 structure | 30% | 30% | 30% | 20% |
| Core geometry | 30% | 30% | 30% | 20% |
| AF3 free region | — | — | — | 20% |
| Original free region | — | — | — | 5% |
| Refolding consistency | — | — | — | 5% |
| Sequence | 20% | 20% | 20% | 15% |
| Physicochemical properties | 20% | 20% | 20% | 15% |
| **Total** | **100%** | **100%** | **100%** | **100%** |

The first three modes reuse archived global, sequence and physicochemical
utilities. The two constrained modes reuse archived core utilities. Fixed
backbone uses the recorded 18-site backbone geometry when complete.
Partial backbone adds global and common-core metrics while retaining the
original free-region and consistency utilities. Local and free-region
pLDDT receive no additional weight in the geometry terms.

Each `New_*_contribution` equals the corresponding utility on a 0–100 scale
times its fractional weight. Their sum gives `Score`. The previous values
remain available in `Old_Score`, `Old_Rank` and `Old_Score_basis`.

## Read and verify the output

| File under `final_evaluation/` | Contents |
| --- | --- |
| `comparison_all_reweighted.xlsx` | Four display sheets and a `model_summary` sheet with counts, means and maxima |
| `<mode>_all_candidates.tsv` | Every original candidate, including repeated sequences |
| `<mode>.tsv` | Highest-scoring representative of each identical sequence with combined model labels |
| `reweight_audit.json` | Weights, archive and plan paths, score verification flag and model summaries |

Ranking starts over for each sample and condition within a mode. Display rows
are ranked again after duplicates are collapsed. Model summaries use all
original candidates. Directory verification checks the weights, score sums,
ranks, displayed task IDs and scores, and model statistics against the full
candidate tables.

To check an Excel file on its own, run the following command.

```bash
designchord final verify --workbook comparison_all_reweighted.xlsx
```

Workbook-only verification omits archive checks. It reports when deduplication
prevents an independent check of a model summary.

## Standalone scripts

The three scripts can also run together outside the installed package.
Keep them in one directory. Pass `--output final_evaluation` explicitly to
the standalone scorer to match the CLI, since the original script defaults
to `reweighted_v4`.

| DesignChord command | Standalone program |
| --- | --- |
| `designchord final score` | [005_final_score.py](005_final_score.py) |
| `designchord final submit` | [run_final_evaluation.py](run_final_evaluation.py) |
| `designchord final verify` | [verify_final_scores.py](verify_final_scores.py) |

Use `--help` after any action for its complete options. The standalone
scorer also supports `--write-job FILE` to prepare a job with explicit
archive and plan paths without submitting it.
