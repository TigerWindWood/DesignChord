# Verify archived results

[Overview](../README.md) · [Example data](../examples/verification/) · [Public benchmark](../examples/verification/proteingym/README.md)

Use `verify` to check whether recorded rows cover a declared plan and reproduce stored summaries. It reads tables and file hashes, runs no models and requires no GPU. A passing report establishes consistency of the supplied evidence. It cannot establish biological activity, experimental validity or performance against a competing workflow.

## Reproduce the examples

Run these commands from the repository root on Linux or macOS with Python 3.10 or later. The verification path needs only the standard library. You can run it from a checkout without installing the full project.

```bash
python3 scripts/reproduce_verification.py --out runs/verification-demo
```

The last line starts with `REPLAY_OK`. Open `runs/verification-demo/replay.json` and follow the report paths relative to that file.

| Example | What it checks | Expected result |
| --- | --- | --- |
| [Instrument](../examples/verification/instrument/task-v2.json) | 12 readings, 3 forecasts and a separate review ledger | `PASS` with 18 comparisons |
| [Paired forecasts](../examples/verification/paired/task.json) | 8 cells, 2 methods, 2 records per method and a deliberately absent certificate | `PASS_WITH_LIMITS` with 16 comparisons |
| [ProteinGym](../examples/verification/proteingym/public.json) | Hierarchical means of 21,049 published score cells | 97 summaries match within tolerance, 17 cells are missing |
| [Small checks](../examples/verification/checks/) | Unequal repeats, partition overlap, metadata changes and paired durations | The replay detects the intentional errors in temporary copies |

To audit a single bundle, pass a versioned task, a directory or ZIP, and a separate output directory.

```bash
python3 -m designchord verify \
  --config examples/verification/paired/task.json \
  --input examples/verification/paired/data \
  --out runs/audit
```

The equivalent command for an existing `collect` wrapper is below. The two verification flags must appear together. Ordinary `collect` behavior is unchanged. The `--results` option selects a different input format and cannot accompany the verification flags.

```bash
python3 -m designchord collect \
  --verification-config examples/verification/paired/task.json \
  --verification-input examples/verification/paired/data \
  --out runs/audit
```

## How records from different models line up

Every row belongs to a `(target, candidate)` pair. A local label such as `cell-1` can appear on two benches. The registry also provides a unique `origin` for lookup when a table has only a ticket number.

| Source | Entity lookup | Observation identity within an entity | Aggregation |
| --- | --- | --- | --- |
| [Alpha](../examples/verification/paired/data/alpha.tsv) | `target` and `candidate` | `alpha`, `run`, zero-based `draw` | Median over draws, then runs |
| [Beta](../examples/verification/paired/data/beta.tsv) | `ticket` maps to registry `origin` | `beta`, `batch`, one-based `position` | Median over positions, then batches |

Beta rows arrive in reverse cell order. The verifier matches identities and preserves each method's indexing convention. It never pairs rows by position or combines the two methods into one score.

The first two rows of [summary.tsv](../examples/verification/paired/expected/summary.tsv) show the two recomputed values in milliseconds.

| target | candidate | stored.alpha_ms | stored.beta_ms |
| --- | --- | ---: | ---: |
| bench-A | cell-1 | 11 | 15.5 |
| bench-A | cell-2 | 14 | 17.5 |

The `stored.` prefix names the configured summary table. The values in `summary.tsv` are recomputed. For `bench-A` and `cell-1`, Alpha has 10 and 12 ms, while Beta has 15 and 16 ms. [comparisons.tsv](../examples/verification/paired/expected/comparisons.tsv) shows the archived and recomputed values together. A missing or duplicated record leaves its group's result blank and fails the audit. An unaffected group remains visible.

## Read a report

The CLI prints the report path. For the paired example, the latest result is indexed by `runs/audit/report/verification/paired-forecasts/1.0.0/latest.json`. Resolve its `report` field relative to the directory containing `latest.json`.

| File under `audits/<run-id>/` | Use |
| --- | --- |
| `report.md` | Check status, coverage, declared relationships and the first 20 diagnostics. |
| `summary.tsv` | Inspect one row per registered entity and one column per declared summary field. |
| `comparisons.tsv` | Trace each stored value to its recomputed value, unit, signed difference and absolute tolerance. |
| `issues.tsv` | Find every warning or error by file, row, key and field. |
| `candidates.tsv`, `origins.tsv`, `design_outputs.tsv` | Trace registry entries to their source records and archived outputs. |
| `observations.tsv` | Inspect original columns, normalized keys, source row, registration and evidence level. |
| `audit.json`, `task.json` | Inspect all diagnostics, input and code hashes, runtime information and the exact task definition. |
| `SHA256SUMS` | Check the delivered files, for example with `sha256sum -c SHA256SUMS` in that directory on Linux. |

`delta` is the stored value minus the recomputed value. For a review ledger it is the review value minus the original observation. A comparison passes when `abs(delta) <= tolerance`. Check the overall status before interpreting individual comparisons. Incomplete groups can fail before any numerical comparison is possible.

| Status | Exit code | Interpretation |
| --- | ---: | --- |
| `PASS` | 0 | All declared checks passed. |
| `PASS_WITH_LIMITS` | 0 | Numerical checks passed with a declared gap in supporting evidence. |
| `FAIL` | 2 | At least one audit error occurred. Inspect `issues.tsv`. |

Add `--strict-evidence` to either command to make a declared evidence gap fail the audit. On the paired fixture this intentionally produces `FAIL` because `calibration.txt` is absent. Missing required tables, incorrect hashes and missing planned rows are always errors. Invalid CLI syntax exits with 2. Setup errors such as an unreadable task file exit with 1.

Each task ID and version has a frozen `definition.json` under the output root. Increment the version when changing the task. A conflicting definition for the same version produces `task_version_conflict`. Runs have content-derived IDs. A changed audit retains the previous run, and `latest.json` points to the newest attempt, including failures. A `running` marker indicates an incomplete attempt. A repeat delivery checks the previous files against the newly generated files. If a prior report was edited, the verifier preserves it, records the conflict in `latest.json` and exits with 1. Use a new output root to inspect a fresh copy.

## Describe another archive

Copy one of the example tasks into a separate working directory and edit the JSON. Use paths relative to the evidence root. ZIP files must have the same internal paths as a directory input. The verifier reads ZIP entries in place.

| Task field | Contract |
| --- | --- |
| `schema_version` and `task` | Use schema 1 and specify `id`, `version` and a short `definition`. |
| `tables` | Map each logical table to a file. Supported formats are TSV, CSV and JSON objects or arrays. A `columns` mapping uses canonical names as keys and source headers as values. `constants` adds fixed values. `resolve_entity_by` names unique registry fields. |
| `registry` and `origins` | Name the registry table and the keys identifying distinct source records. Every entity needs an origin. |
| `observations` and `kinds` | List observation tables. Each kind declares its axes, explicit `key_axes` order, metrics and planned levels. Use separate plans for unequal repeat counts. |
| `metrics` | Declare units, absolute tolerances and optional `min` or `max` bounds. Use decimal strings. Where units are recorded, configure the table's `unit_fields`. |
| `summaries` | Name the stored summary table and its checks. Each check selects a kind and metric, optionally filters axes with `where` and takes medians in `reduce` order, innermost first. |
| `validations` | Identify a review ledger, the scoped keys, metrics and declared relationship. Use `same_origin` for a derived copy. `separate_record` rejects a byte-identical source. Different bytes alone cannot demonstrate independence. |
| `constraints`, `transfers` and `design_outputs` | Optionally enforce counts and uniqueness, check values copied between tables, or record producers for archived outputs. |
| `checksum_manifest` and `expected_zip_sha256` | Optionally verify member bytes and pin the entire ZIP independently. A manifest covers every consumed directory file or every ZIP member other than itself. |
| `availability` | Declare additional evidence paths and the limitation caused by their absence. ZIP patterns can detect whether any file in a category is present. |

The instrument example shows why the reduction order matters. For `rack-A/G01`, piece P has readings of 1.00, 1.10 and 1.20 mm. Piece Q has one reading of 3.10 mm. The median of the two piece medians is 2.10 mm. Pooling all four readings gives 1.15 mm and gives P more weight. The synthetic review file deliberately differs by 0.01 mm, within its 0.02 mm tolerance.

An observation marked `table_only` was checked from recorded values. With both `artifact_path` and `artifact_hash` declared, `artifact_hash_verified` means the artifact bytes matched the recorded SHA-256. Metrics are still read from the table. Treat task definitions as trusted configuration and review exported source columns before sharing any real report.

## Independent checks

The small utilities use the fixtures in [checks](../examples/verification/checks/). The grouped-table utility has its own flat config schema. Its optional `--out` accepts a new directory and writes `summary.json` and `comparison.tsv`.

```bash
d=examples/verification/checks
python3 -m designchord.checks.table "$d/demo.json"
python3 -m designchord.checks.replicates "$d/replicates.tsv" \
  --group case --cluster batch --point repeat --value reading
python3 -m designchord.checks.timing "$d/times.tsv"
python3 -m designchord.checks.labels --project demo --revision v1 item_A item_B
python3 -m designchord.checks.blind < "$d/receipt_demo.json"
```

The repeat check compares row-based and cluster-based standard errors in balanced data. The timing check pairs fresh measurements with matching workloads, devices, budgets and clocks. It accounts for failed and reused rows separately. The labels command registers opaque IDs without opening source files. The blind check records a metadata fingerprint. Retain that fingerprint separately and pass it back with `--anchor` to detect changed metadata. It does not verify underlying file contents or evaluate outcomes.

Run just the verification tests from a checkout with these commands.

```bash
python3 -m unittest discover -s tests -p 'test_verification*.py'
python3 -m unittest discover -s tests -p 'test_checks*.py'
```
