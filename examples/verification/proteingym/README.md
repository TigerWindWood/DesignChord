# Reproduce published ProteinGym summary statistics

This fixture checks the aggregation of published assay statistics. It contains no sequences, structures, model parameters or per-variant predictions.

## Run the check

From the repository root, choose a new output directory.

```bash
python3 -m designchord.checks.table examples/verification/proteingym/public.json \
  --out runs/public-check
```

Inspect `summary.json` for coverage and `comparison.tsv` for one row per method. The frozen tables contain 97 methods and 217 assays covering 186 proteins. There are 21,049 score cells, including 17 blank cells. Blank cells are reported and omitted from means.

For each method, average available assay correlations within each protein and category. Average the protein means within each category. Then average the category means with equal weights. All 97 values agree with the recorded three-decimal summaries within the absolute tolerance of 0.00050001. For 80 methods, averaging all available assays directly changes the result by more than 0.01 compared with the hierarchical mean.

This check reproduces arithmetic on existing results. It provides no estimate of DesignChord's predictive accuracy.

## Provenance

The [upstream Spearman tables](https://github.com/OATML-Markslab/ProteinGym/tree/144fe22b07dfaeec2b366f2346203a9838a55b4c/benchmarks/DMS_zero_shot/substitutions/Spearman) come from OATML-Markslab/ProteinGym at commit `144fe22b07dfaeec2b366f2346203a9838a55b4c`. The [upstream MIT license](ProteinGym_LICENSE.txt) accompanies these derived tables.

| Source file | Derived file | Retained information |
| --- | --- | --- |
| `DMS_substitutions_Spearman_DMS_level.csv` | [public_records.tsv](public_records.tsv) | Method, selection category, protein, assay and Spearman correlation |
| `Summary_performance_DMS_substitutions_Spearman.csv` | [public_reference.tsv](public_reference.tsv) | Method and published `Average_Spearman` |

`M001` onward follows the original method column order. `U001` and `A001` onward follow independently sorted unique UniProt and DMS identifiers. Both tables use the same method labels. The [configuration](public.json) pins the derived files by SHA-256.

## Rebuild the fixture

To reproduce the transformation, place the two original CSVs in the current directory. The [rebuild script](../../../scripts/rebuild_benchmark.py) checks both input digests and both derived digests before writing a new directory. It makes no network calls.

```bash
python3 scripts/rebuild_benchmark.py \
  --assays DMS_substitutions_Spearman_DMS_level.csv \
  --published Summary_performance_DMS_substitutions_Spearman.csv \
  --out runs/rebuilt
python3 -m designchord.checks.table runs/rebuilt/public.json
```

[Full verification guide](../../../docs/verification.md)
