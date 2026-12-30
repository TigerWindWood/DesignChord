# Verification of archived results

[Overview](../README.md) · [Example data](../examples/verification/) · [Public benchmark](../examples/verification/proteingym/README.md)

The `verify` command assesses the completeness and numerical reproducibility of an archived analysis. It matches observations to a prespecified sampling plan, checks file integrity and recalculates the reported summaries. All calculations use existing records. No model inference or GPU access is required.

A numerical match establishes that the supplied observations reproduce a reported value under the specified aggregation rule. It cannot establish the accuracy of a prediction or the independence of the observations.

## What the benchmark checks cover

| Check | Evidence provided |
| --- | --- |
| Final evaluation regression tests | Synthetic records exercise score calculations, group ranks, duplicate handling and workbook checks across the four mode labels. |
| `designchord final verify` | Checks consistency of the saved final evaluation results. A workbook alone may omit repeated records needed to verify model summaries. |
| Optional installed-model test | Exercises the ProteinMPNN and ESM-IF1 interfaces when the external software and test input are available. A skipped test provides no evidence of model execution. |

These checks do not reproduce the [five-model benchmark](workflow.md#benchmark-coverage)
from its original inputs. A passing release report therefore cannot establish
that all 14 combinations ran successfully.

## Release validation

From the repository root, `python -m scripts.validate_release -o runs/validation` runs the test suite, recalculates the published soluble expression summary statistics and reproduces the reference analyses below. Each invocation requires a new destination. The suite isolates the user configuration during testing. Installed-model tests retain their existing eligibility rules.

The optional external checks use the archived files described in the [NMR panel](../examples/verification/ensembles/) and the converted records from the [experimental cohort analysis](../examples/verification/biophysics/). The optional registry supplies a further independent cohort. The evidence reporter accepts a separate `--biophysics` observation table for that registry.

```bash
python -m scripts.validate_release -o runs/validation-extended \
  --ensembles /path/to/pdb-files --cohorts runs/cohorts \
  --registry /path/to/archive/mapping.tsv
```

The machine-readable result in `validation.json` records dependency versions, the Git revision when available, the number of tests and the identity and reason for each skip. A value of `null` denotes an optional panel that was not requested. A successful run with skipped tests is reported as `PASS_WITH_SKIPS`. An exception during a check records `FAIL` and terminates the command with a nonzero exit status. An interrupted run can leave an `INCOMPLETE` marker. Inspect `tests.log`, `tests.json` and `replay.log` for the underlying checks.

The validation separates three questions. Software regression tests examine data processing. Numerical comparisons examine reproducibility of stored quantities. Experimental records describe the availability and provenance of endpoint measurements. None of these checks estimates the accuracy of a newly fitted predictor.

## Reference analyses

The examples run from the repository root on Linux or macOS with Python 3.10 or later. They use the standard library and require no installation.

```bash
python3 scripts/reproduce_verification.py --out runs/verification-demo
```

A successful run ends with `REPLAY_OK`. The file `runs/verification-demo/replay.json` records the benchmark results and the relative paths to both synthetic reports.

| Dataset | Purpose | Expected outcome |
| --- | --- | --- |
| [Instrument calibration](../examples/verification/instrument/task-v2.json) | Check 12 readings and 3 predictions against an additional review table and stored summaries. | 18 comparisons, `PASS` |
| [Paired predictions](../examples/verification/paired/task.json) | Match two methods across eight units with two observations per method and unit. A calibration certificate is deliberately absent. | 16 comparisons, `PASS_WITH_LIMITS` |
| [ProteinGym](../examples/verification/proteingym/README.md) | Reproduce published Spearman correlations using hierarchical means. | All 97 summaries agree within rounding tolerance. The source contains 17 missing values. |
| [Diagnostic examples](../examples/verification/checks/) | Test unequal replication, overlap between data partitions, metadata changes and timing comparisons. | The verifier detects the discrepancies introduced into temporary copies. |

## Verification of a single archive

An analysis requires a versioned task definition, a directory or ZIP archive containing the source records, and a separate output directory.

The JSON task definition and individual CSV, TSV and JSON tables can be
gzip-compressed. Keep the `.gz` suffix in the filename and declare the
underlying table format as usual. A checksum for a compressed file covers its
stored bytes, including the gzip header. The verifier reads compressed tables
inside ZIP archives without extracting them.

The verifier checks the resolved report paths before writing. A link inside
the report directory cannot redirect an audit into the input directory or
outside the selected output root.

```bash
python3 -m designchord verify \
  --config examples/verification/paired/task.json \
  --input examples/verification/paired/data \
  --out runs/audit
```

Existing workflows that invoke `collect` can use the equivalent command below. The verification options must be supplied together and are mutually exclusive with `--results`.

```bash
python3 -m designchord collect \
  --verification-config examples/verification/paired/task.json \
  --verification-input examples/verification/paired/data \
  --out runs/audit
```

## Matching observations across models

The paired example uses synthetic latency predictions to illustrate how two models can report the same entities under different identifiers. A cell label is unique only within a bench. The pair `(target, candidate)` identifies a cell across the study. The registry also assigns each cell a unique `origin` for tables that record only a ticket number.

| Source | Link to the registry | Within-cell identifiers | Order of aggregation |
| --- | --- | --- | --- |
| [Alpha](../examples/verification/paired/data/alpha.tsv) | `target` and `candidate` | `run` and zero-based `draw` | Median across draws, then across runs |
| [Beta](../examples/verification/paired/data/beta.tsv) | `ticket` corresponds to `origin` | `batch` and one-based `position` | Median across positions, then across batches |

Beta lists the cells in reverse order. Matching by identifier preserves the correct correspondence without assuming that row positions, draws and batch positions are interchangeable. Each method retains its own summary column.

The first two rows of [summary.tsv](../examples/verification/paired/expected/summary.tsv) report the recalculated medians in milliseconds.

| target | candidate | stored.alpha_ms | stored.beta_ms |
| --- | --- | ---: | ---: |
| bench-A | cell-1 | 11 | 15.5 |
| bench-A | cell-2 | 14 | 17.5 |

For `bench-A/cell-1`, the two Alpha observations (10 and 12 ms) yield a median of 11 ms. The corresponding Beta observations (15 and 16 ms) yield a median of 15.5 ms. The prefix `stored.` identifies the source table for comparison. The entries above are recalculated from the observations.

[comparisons.tsv](../examples/verification/paired/expected/comparisons.tsv) pairs each archived estimate with its recalculated value. A missing or duplicate observation invalidates its group and leaves the corresponding summary cell blank. Estimates for unaffected groups remain available.

## Interpretation of the verification report

The command prints the report location. For the paired example, `runs/audit/report/verification/paired-forecasts/1.0.0/latest.json` identifies the latest attempt. Its `report` path is relative to the directory containing `latest.json`.

| Output in `audits/<run-id>/` | Contents |
| --- | --- |
| `report.md` | Overall status, coverage, source relationships and up to 20 diagnostic entries |
| `summary.tsv` | One row per registered entity and one column per recalculated summary |
| `comparisons.tsv` | Archived and recalculated values, measurement units, signed differences and absolute tolerances |
| `issues.tsv` | All discrepancies and evidence gaps, including source locations and affected keys |
| `candidates.tsv`, `origins.tsv`, `model_outputs.tsv` | Registry entries, contributing records and archived outputs |
| `observations.tsv` | Original fields, normalized identifiers, source rows and evidence available for each observation |
| `audit.json`, `task.json` | Diagnostic records, checksums, software environment and task specification |
| `SHA256SUMS` | Output checksums, verifiable on Linux with `sha256sum -c SHA256SUMS` in the report directory |

The signed difference (`delta`) is the archived value minus the recalculated value. When comparing two observation tables, the verifier subtracts the original observation from the review value. A comparison passes when `abs(delta) <= tolerance`.

Interpret the overall status alongside the number of comparisons. A missing group can invalidate an analysis before a numerical comparison is possible.

| Status | Exit code | Interpretation |
| --- | ---: | --- |
| `PASS` | 0 | All specified checks passed. |
| `PASS_WITH_LIMITS` | 0 | The numerical checks passed, but some supporting evidence was unavailable. |
| `FAIL` | 2 | At least one check failed. The affected records appear in `issues.tsv`. |

With `--strict-evidence`, missing supporting material constitutes an error. The paired example therefore returns `FAIL` in strict mode because `calibration.txt` is absent. Missing required tables, incorrect checksums and missing planned observations always cause failure. Invalid command syntax returns exit code 2. An unreadable configuration or other setup error returns 1.

### Version history and report integrity

The first run stores the task definition in `definition.json`. A revised definition requires a new version. Reusing the original ID and version with a different definition produces `task_version_conflict`.

The instrument example now declares its forecast table under `model_outputs` and writes `model_outputs.tsv`. If you ran an earlier revision of this example, use a fresh output directory to keep the archived report intact. Update older task definitions that declare output tables to use `model_outputs` before replay.

Each distinct audit has a content-derived identifier. Previous reports remain available when the audit changes. The `latest.json` record tracks the most recent attempt, including failed attempts. A status of `running` indicates that the attempt has yet to complete.

On a repeat run, the verifier compares the existing report files with the newly generated files. If the two sets differ, the verifier preserves the original files, records the discrepancy in `latest.json` and exits with code 1. A separate output directory allows comparison with a fresh copy.

## Task specification

The example JSON files provide templates for other studies. All source paths are relative to the data directory or archive root. ZIP members are read in place and follow the same directory structure as uncompressed inputs.

| Field | Specification |
| --- | --- |
| `schema_version` and `task` | Schema 1 requires a task `id`, `version` and description (`definition`). |
| `tables` | Each table references a TSV, CSV or JSON file. JSON may contain one object or an array of objects. In `columns`, each canonical field maps to a source header. `constants` supplies fixed values. `resolve_entity_by` specifies the unique registry fields used for matching. |
| `registry` and `origins` | The registry identifies entities. Origin keys distinguish source records. Each entity requires at least one origin. |
| `observations` and `kinds` | Observation tables supply the records for each measurement type. Each type defines its axes, `key_axes` order, metrics and expected levels. Separate plans accommodate unequal replication. |
| `metrics` | Each metric has a unit and an absolute tolerance, with optional `min` and `max` bounds. Decimal strings preserve the stated precision. `unit_fields` identifies source columns containing units. |
| `summaries` | Each check names the source field, observation type and metric. The optional `where` filter restricts the observations. `reduce` specifies the order of successive medians, starting with the innermost level. |
| `validations` | Each entry specifies the comparison table, observations, metrics and relationship to the original data. `same_origin` denotes a derived copy. `separate_record` rejects a byte-identical source. Different file contents alone cannot demonstrate independent replication. |
| `constraints`, `transfers` and `model_outputs` | Optional checks cover row counts, uniqueness, consistency between tables and attribution of archived outputs. |
| `checksum_manifest` and `expected_zip_sha256` | A manifest covers all files used from a directory or every ZIP member except the manifest itself. A separate digest can identify the entire archive. |
| `availability` | Each entry records the expected supporting material and the consequence of its absence. ZIP patterns can establish whether a category contains at least one file. |

### Unequal replication

In the instrument example, `rack-A/G01` contains three technical readings for specimen P (1.00, 1.10 and 1.20 mm) and one for specimen Q (3.10 mm). Taking the median within each specimen and then across specimens gives 2.10 mm. Pooling all four readings gives 1.15 mm because specimen P contributes three of the four observations.

The review table includes a deliberate offset of +0.01 mm. This falls within the specified absolute tolerance of 0.02 mm.

### Evidence for individual observations

`table_only` indicates that verification relied on the reported values. When both `artifact_path` and `artifact_hash` are supplied, `artifact_hash_verified` records a match between the source file and its SHA-256 digest. In both cases, the numerical analysis uses values from the table.

Task definitions are trusted configuration files. The exported tables retain original source columns, which may include unpublished information.

## Supplementary diagnostics

The [example tables](../examples/verification/checks/) support five standalone checks.
The grouped-table command uses a separate configuration schema. The first three
commands accept plain or gzip-compressed files and print JSON to standard output.

```bash
d=examples/verification/checks
python3 -m designchord.checks.table "$d/demo.json"
python3 -m designchord.checks.replicates "$d/replicates.tsv" \
  --group case --cluster batch --point repeat --value reading
python3 -m designchord.checks.timing "$d/times.tsv"
python3 -m designchord.checks.labels --project demo --revision v1 item_A item_B
python3 -m designchord.checks.blind < "$d/receipt_demo.json"
```

| Command | Scope of the check |
| --- | --- |
| `table` | Recalculates grouped statistics and checks for overlap between declared data partitions. |
| `replicates` | Compares standard errors calculated across rows and across clusters of equal size. |
| `timing` | Pairs new observations with matching workloads, devices, resource budgets and clocks. Failed and reused runs are counted separately. |
| `labels` | Registers anonymized identifiers without reading the associated source files. |
| `blind` | Compares the supplied metadata with a separately retained fingerprint (`--anchor`). This check covers metadata alone and provides no evidence about experimental outcomes. |

### Saving diagnostic reports

Add `--out DIRECTORY` to any of the following checks to save the JSON result
as `summary.json` alongside a TSV file. Each check writes both files in a
temporary directory and publishes them together. An existing destination is
left untouched.

| Check | Detail file | Contents |
| --- | --- | --- |
| `table` | `comparison.tsv` | Recorded and recalculated values by group and metric |
| `replicates` | `replicates.tsv` | Observation counts, standard errors and their ratio by group |
| `timing` | `pairs.tsv` | Time ratios by case and pair, with reasons for exclusions |

Numbered labels appear in natural order, so `run2` precedes `run10`.
The timing and replicate summaries include the mean and sample standard
deviation of defined ratios. With only one ratio the standard deviation is
`null`. With none, both statistics are `null`. The two detail files show
up to ten significant digits, leave missing values blank and retain zeroes.
The JSON output preserves the full numeric values.

### Regression tests

The following commands restrict the test suite to verification and statistical checks.

```bash
python3 -m unittest discover -s tests -p 'test_verification*.py'
python3 -m unittest discover -s tests -p 'test_checks*.py'
```
