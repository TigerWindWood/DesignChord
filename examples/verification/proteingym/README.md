# Reproducibility of ProteinGym summary statistics

The analysis tests whether hierarchical aggregation of published assay-level Spearman correlations reproduces the corresponding ProteinGym summary statistics. The dataset contains 97 methods evaluated across 217 assays for 186 proteins. Only published statistics and anonymized identifiers are included.

## Reference analysis

Run the following command from the repository root with a new output directory.

```bash
python3 -m designchord.checks.table examples/verification/proteingym/public.json \
  --out runs/public-check
```

The method-by-assay table contains 21,049 entries, of which 17 lack a reported correlation. These missing values are counted in `summary.json` and excluded from the corresponding means. The file `comparison.tsv` reports one comparison per method.

## Aggregation and results

For each method, the analysis first averages assay-level correlations for each protein within a selection category. It then averages the protein means within each category and assigns equal weight to the five category means. This procedure limits the contribution of proteins represented by multiple assays.

All 97 recalculated correlations agreed with the published three-decimal values within the specified absolute tolerance (0.00050001). For 80 of the 97 methods, the absolute difference between the hierarchical mean and the unweighted mean across individual assays exceeded 0.01.

The comparison isolates the effect of statistical aggregation. No models were evaluated in this analysis, and the results do not measure the predictive accuracy of DesignChord.

## Provenance

The [upstream Spearman tables](https://github.com/OATML-Markslab/ProteinGym/tree/144fe22b07dfaeec2b366f2346203a9838a55b4c/benchmarks/DMS_zero_shot/substitutions/Spearman) come from OATML-Markslab/ProteinGym at commit `144fe22b07dfaeec2b366f2346203a9838a55b4c`. The [upstream MIT license](ProteinGym_LICENSE.txt) accompanies these derived tables.

| Source file | Derived file | Retained information |
| --- | --- | --- |
| `DMS_substitutions_Spearman_DMS_level.csv` | [public_records.tsv](public_records.tsv) | Method, selection category, protein, assay and Spearman correlation |
| `Summary_performance_DMS_substitutions_Spearman.csv` | [public_reference.tsv](public_reference.tsv) | Method and published `Average_Spearman` |

Method identifiers (`M001` onward) follow the column order in the source table. Protein (`U001`) and assay (`A001`) identifiers follow the lexicographic order of the unique UniProt and DMS identifiers, respectively. The [analysis specification](public.json) records the SHA-256 digest of each derived table.

## Regenerating the derived tables

The [conversion script](../../../scripts/rebuild_benchmark.py) reads the two source CSV files from the current directory and verifies the checksums of both source files and both derived tables before writing a new directory. The conversion runs offline.

```bash
python3 scripts/rebuild_benchmark.py \
  --assays DMS_substitutions_Spearman_DMS_level.csv \
  --published Summary_performance_DMS_substitutions_Spearman.csv \
  --out runs/rebuilt
python3 -m designchord.checks.table runs/rebuilt/public.json
```

[Full verification guide](../../../docs/verification.md)
