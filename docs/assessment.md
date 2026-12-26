# Retrospective assessment of archived predictions

An evaluation requires forecasts that can be attributed to a method and observations obtained under comparable conditions. The assessment module accepts anonymous numeric tables. It computes aggregate performance without estimating properties from sequences, assigning ranks to individual samples or invoking external models.

## Offline examples

Run these commands from the repository root with Python 3.10 or later. Each example requires a fresh destination.

```bash
python -m designchord assess --demo -o runs/assessment-demo
python -m scripts.assess_controls -o runs/published-expression
```

The first command exercises the scoring rules with synthetic data. The second recalculates accuracy, sensitivity, specificity and the Matthews correlation coefficient (MCC) from 12 published confusion matrices. The matrices describe one balanced test set of 3,100 observations from [Hon et al. (2021), Table 1](https://doi.org/10.1093/bioinformatics/btaa1102). For example, row 1 gives 58.45% accuracy, 60.58% sensitivity, 56.32% specificity and an MCC of 0.169. These are published external results. The marginal counts cannot support a paired comparison with a new method.

## Matching and registration

Prepare separate UTF-8 tab-delimited tables. The exact headers appear below. Each key combines an anonymous identifier, an endpoint and a prespecified context identifier. A context represents the assay definition and conditions. Identical keys must refer to the same experimental unit in both tables. Reduce replicates according to a prespecified rule before registration. Each key receives equal weight, so repeated contexts for one unit do not constitute independent evidence.

**Forecasts**

```text
id	endpoint	context	a	b
I01	solubility	C1	0.7	0.5
I02	solubility	C1	0.3	0.1
```

**Observations**

```text
id	endpoint	context	value
I02	solubility	C1	0
I01	solubility	C1	1
```

Columns `a` and `b` represent two masked series of previously recorded forecasts. An empty cell indicates missing data. Register every eligible key, including keys with no forecasts. Observation rows may be missing. Duplicate keys and unregistered observation keys cause an error. Do not include sequence data, identities or free text.

| Endpoint | Forecast | Observation and scope |
| --- | --- | --- |
| `solubility` | Probability | Binary solubility under the stated conditions |
| `soluble_expression` | Probability | Binary soluble expression in a defined experimental system. Quantitative yields and separate expression flags require distinct analyses. |
| `oligomeric_state` | Probability of a monomer | Binary monomer status. A negative label does not specify stoichiometry. |
| `thermal_stability` | Temperature in °C | First thermal transition, Tm1 |
| `aggregation` | Temperature in °C | Aggregation onset, Tagg. This endpoint does not quantify generic aggregation propensity. |

Binary observations use 0 or 1. Right-censored temperature observations retain the greater-than sign, for example `>90`. Declare the positive class, units, inclusion criteria and context identifiers before inspecting outcomes.

```bash
python -m designchord assess --predictions predictions.tsv -o runs/study
python -m designchord assess --predictions predictions.tsv --outcomes observations.tsv -o runs/study
```

The first command writes a registration receipt without reading observations. Store its printed fingerprint separately. Supplying that fingerprint via `--anchor` during the second invocation also detects a replaced receipt. The assessment verifies the forecast and scorer digests before reading observations. Results are written once to `results/metrics.tsv` and `results/assessment.json`. The receipt establishes file integrity. It cannot prove that outcomes were previously inaccessible. Independent prospective validation requires external custody of unseen outcomes and a time-stamped study protocol.

## Interpretation

For each method, `n` counts observed keys with a forecast and `n_exact` excludes censored observations. Binary loss is the mean squared probability error (Brier score). Temperature loss is mean absolute error (MAE) in °C over exact observations. Lower values indicate smaller errors. An observation above a bound contributes at least the positive part of the bound minus the forecast to the all-record absolute error. The lower bound does not identify the actual error.

Paired losses use the same exact observations for both methods. The difference equals loss A minus loss B, with negative values favoring A on that subset. Report coverage with every estimate. A missing comparison yields `NOT_ESTIMABLE`, with `NA` in TSV and `null` in JSON. Results are descriptive. They provide no evidence of performance on another population without independent validation.

## Published controls and reproducibility

For independent verification of the published metrics, use the optional Conda environment. The core assessment commands above require only the Python standard library in a source checkout.

```bash
conda env create -f environment-assessment.yml
conda activate designchord-assessment
python -m scripts.assess_controls --cross-check -o runs/verified-expression
```

To reproduce the other controls, first prepare the [verified experimental archives](../examples/verification/biophysics/README.md). Then run the command below.

```bash
python -m scripts.assess_controls --cohorts runs/cohorts --cross-check -o runs/controls
```

The analysis verifies the source digests. For each study of computationally generated proteins, the reference probability equals the observed fraction in the remaining studies. In the antibody cohort, the reference temperature equals the median outside each of five folds within that study. Folds follow the order of SHA-256 digests of anonymous identifiers prefixed with `masked-antibodies-v1/`, assigned cyclically from zero. All controls are constant within the held-out group and use no molecular features.

| Reference endpoint | Available observations | Control error |
| --- | ---: | ---: |
| Solubility | 541 across 11 studies | Brier 0.12815 |
| Monomer status | 426 across 10 studies | Brier 0.22873 |
| Tm1 | 151 antibodies | MAE 2.263 °C |
| Tagg | 146 exact values and 5 right-censored values | Exact-only MAE 6.370 °C. All-record MAE at least 6.714 °C. |

The cohorts contain no comparable individual soluble expression measurements. The published confusion matrices remain separate. These controls quantify reference error only. The assessment makes no claim about DesignChord predictive performance.

## Small paired rank panels

For exploratory rank analyses, `designchord.checks.paired_ranks.panel` accepts two dictionaries of aligned numeric vectors on three to eight complete units. This limit keeps exhaustive enumeration feasible. Call `holm` once on the returned panel to adjust its prespecified family of association tests.

```python
from designchord.checks.paired_ranks import holm, panel

result = panel({"A": [1, 1, 2, 3], "B": [1, 3, 2, 4]}, {"Y": [1, 2, 3, 4]})
holm(result)
print(result["endpoints"]["Y"])
```

The calculation uses Spearman correlations with average ranks for ties, two-sided exact permutation tests of association and within-panel differences in correlation. The permutation tests assume exchangeability and do not test superiority between methods. Paired percentile intervals enumerate all bootstrap draws with multiplicity, conditioning on both correlations being defined. Report retained and total draws. At this sample size the intervals are descriptive. Agreement with a computational outcome cannot establish experimental accuracy.
