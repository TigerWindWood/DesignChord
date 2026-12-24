# Statistical assessment of published measurements and predictions

The optional module `designchord.checks.published` computes aggregate statistics from two anonymous tables. It runs with the Python standard library and leaves the original `designchord assess` command unchanged. All estimates belong to the method that supplied the archived predictions. The scoring software contributes no molecular predictions. The module neither reads structures nor invokes other programs.

## Registration and evaluation

An independent custodian can retain the observation table and distribute its SHA-256 digest. Record the forecast table, the expected outcome digest and the scoring implementation in a new directory. Keep the fingerprint printed at registration separately from that directory.

```bash
python -m designchord.checks.published \
  --predictions forecasts.tsv --outcome-sha256 "$OUTCOME_SHA256" \
  -o runs/published
```

After release of the outcome table, supply the original fingerprint. The program verifies the forecast and scorer digests against the receipt before reading the observations. It rejects a changed outcome table before calculating any statistics. A successful assessment cannot be overwritten by a second invocation.

```bash
python -m designchord.checks.published \
  --predictions forecasts.tsv --outcome-sha256 "$OUTCOME_SHA256" \
  --outcomes outcomes.tsv --anchor "$FINGERPRINT" -o runs/published
```

The receipt documents file integrity. It cannot establish who had access to the outcomes, when a model was frozen or whether related examples appeared in its training set. The exported estimates are labelled `RETROSPECTIVE` even if the source study conducted a blind challenge. Retain any independent custody and sampling records separately.

## Data definition

Both files are tab-delimited UTF-8 text. Preserve the exact column order, including trailing empty fields. The prediction header is

```text
id	endpoint	group	method	value	category
```

The outcome header is

```text
id	endpoint	group	value	category
```

Each combination of anonymous ID, endpoint and group must have exactly one outcome. For each endpoint, every method must have one row for every registered key. Represent a missing forecast with empty value and category fields. Order is immaterial. Use a single protocol and coherent measurement context within each assessment. Provide opaque identifiers for experimental units and study groups. Keep the correspondence to the source table separately.

| Endpoint | Archived prediction | Experimental or reference record |
| --- | --- | --- |
| `solubility` | Numeric relative score | PEG precipitation midpoint in percent, or the qualitative label `Soluble` or `Precipitated` in the value column |
| `soluble_expression` | Yield in mg/L and category `Low`, `Medium` or `High` | Measured yield and the corresponding study category |
| `aggregation` | Numeric score and risk category `Low`, `Moderate` or `High` | Empty value and reference category `Low` or `High` |
| `thermal_stability` | Melting temperature in °C | Measured melting temperature in °C under a comparable assay |
| `oligomeric_state` | One to three ordered composition codes separated by a vertical bar | A single reference composition code |

For the first, fourth and fifth endpoints the category column is empty. Use the same canonical code for equal compositions. A code represents the complete vector of subunit counts. Distinct complexes with the same total subunit count may have different composition codes.

## Statistical definitions

- **Relative solubility.** [Oeller et al.](https://doi.org/10.1093/bib/bbad004), Supplementary Tables S3 and S4. The measured analysis excludes qualitative observations. Pearson and Spearman correlations are computed within groups. A correlation requires at least three observations with variation on both axes. Spearman correlation uses average ranks for ties. The group median weights each eligible group once. The separate `plot_proxy_30_0` sensitivity analysis assigns 30 to Soluble and 0 to Precipitated to approximate the published figure scale. These two values are hypothetical and are never included in the measured analysis.
- **Soluble expression.** [Chang et al.](https://doi.org/10.1038/srep21844), Table 6. Report both exact three-class accuracy and the arithmetic mean of the three one-versus-rest accuracies. The latter includes true negatives. Report MAE, RMSE and correlations for all available observations and separately for the correctly classified subset. This subset depends on the method and does not support a paired comparison between methods.
- **Aggregation risk.** [Heads et al.](https://doi.org/10.1080/19420862.2022.2138092), Table 6. High is the reference positive class. The continuous score provides AUROC and average precision with ties handled together. Two categorical analyses distinguish detection of any risk from a strict High call. Both use the reported categories. Risk labels differ from aggregation onset temperatures.
- **Melting temperature.** [Li et al.](https://doi.org/10.1016/j.csbj.2023.11.006), Supplementary Tables S2 and S3. Absolute errors are expressed in °C. The seven-degree fraction includes observations at the boundary. The 29-case comparison uses S3 rows 1–29. Rows 30 and 31 are separate cases in the supplement. Table S2 and Table S3 describe different cohorts.
- **Complex composition.** [Liu et al.](https://doi.org/10.1038/s42003-026-10126-x), Table 1 and Supplementary Table S5. First-choice accuracy requires an exact match. Cumulative accuracy accepts a match among the submitted alternatives, up to three. All-target accuracy counts a missing submission as a miss. Separate group rows are reported when multiple groups are present. Do not equate an assembly reference with a solution equilibrium measurement.

## Interpretation

The `results/coverage.tsv` table gives registered, available and common counts for each method. In `results/metrics.tsv`, `available` uses each method's own coverage. With multiple methods, `common` uses the intersection of their reported observations before metric-specific restrictions. The separate `all_targets` population applies only to composition. All proportions range from zero to one. Undefined statistics appear as `NA`. The denominator `n` counts observations except for a median of group correlations, where it counts eligible groups. A method without a recorded series has no performance estimate. The JSON receipt reports the number of model invocations and the registration fingerprint.

The [ProtTimbre evaluation notes](https://github.com/TigerWindWood/ProtTimbre/blob/9d165eb4c8350fc68c398814fffb014ecbdfd222/docs/evaluation.md) describe different quantities. Solubility and purification usability scores do not measure yield. Accessible surface describes a particular coordinate model. It does not establish experimental aggregation. The apparent melting temperature depends on assay context. Homomer copy number cannot represent a general heteromeric composition. Do not substitute these quantities solely on the basis of a shared property name.

## Verification

```bash
python -m unittest discover -s tests -p test_published.py -v
```

The tests exercise unequal coverage, repeated score values, conditional regression, alternative risk definitions, exact composition, absent forecasts, malformed records and integrity checks. They use synthetic numerical inputs and do not evaluate any predictor.
