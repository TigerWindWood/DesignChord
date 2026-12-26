# Verification of published biophysical observations

The three sources address different populations and estimands. Their denominators remain separate. These checks establish the numerical reproducibility of archived records. No new predictions or experimental outcomes are produced.

## Data sources and endpoint definitions

| Source | Unit and denominator | Verification |
| --- | --- | --- |
| [Garcia, Dixit and Rocklin, Protein Science (2026)](https://doi.org/10.1002/pro.70453), Data S1 | 614 computationally generated proteins from 11 studies | The binary solubility and monomeric-state annotations are available for 541 and 426 proteins, respectively. A negative monomeric-state annotation leaves the specific assembly unresolved. |
| [Bailly et al., mAbs (2020)](https://doi.org/10.1080/19420862.2020.1743053), Supplementary Table 1 | 152 monoclonal antibodies | NanoDSF reports 151 first thermal transitions and 151 aggregation onsets. Five aggregation onsets are right-censored above 90 °C. Each endpoint has one unreported value. |
| [Hon et al., Bioinformatics (2021)](https://doi.org/10.1093/bioinformatics/btaa1102), Table 1 | One balanced test set of 3,100 sequences | The 12 published confusion matrices share the same test set. The analysis recalculates each reported accuracy at its published precision. The study concerns soluble expression in a specified host. |

[expression.tsv](expression.tsv) is an adaptation of Table 1 in Hon et al., distributed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). It retains the original row order, confusion counts and reported percentage accuracy. Model names and unrelated columns have been omitted. The first two source datasets remain separate from the repository. Consult the authors' terms for [Data S1](https://pmc.ncbi.nlm.nih.gov/articles/PMC12817478/) and [Supplementary Table 1](https://pmc.ncbi.nlm.nih.gov/articles/PMC7153844/) before redistributing derived records.

## Reproduction from archived source files

The conversion script uses the optional dependency `openpyxl` to read the published spreadsheet. The core package and unit tests do not require it. The program verifies the SHA-256 digest of every input before conversion. Run from the repository root with the original [Data S1 CSV](https://pmc-oa-opendata.s3.amazonaws.com/PMC12817478.1/PRO-35-e70453-s002.csv) and the [supplementary ZIP archive](https://pmc-oa-opendata.s3.amazonaws.com/PMC7153844.1/kmab-12-01-1743053-s001.zip).

```bash
python -m scripts.verify_biophysics \
  --garcia PRO-35-e70453-s002.csv \
  --antibodies kmab-12-01-1743053-s001.zip \
  --out runs/cohorts
```

The output contains two registries, separate reports and `verification.json`. Anonymous identifiers follow the original row order. Each reported record must survive a round trip through the evidence reporter with its exact value, unit, context and source. Temperature bounds retain their inequality signs.

## Denominator sensitivity

The estimated proportion depends on which observations enter the denominator. The first column below measures the fraction of registered proteins with documented positive evidence. The second conditions on availability of that endpoint. The third assigns equal weight to each study that reported at least one outcome. The last column gives the range of the pooled observed proportion after omitting one study at a time. The range measures sensitivity to study composition and has no confidence-interval interpretation.

| Published label | Documented among all | Among recorded outcomes | Equal study weights | Omission range |
| --- | ---: | ---: | ---: | ---: |
| Expressed | 541/614 | 541/597 | 94.47% | 89.17–96.00% |
| Soluble | 462/614 | 462/541 | 89.96% | 83.98–88.97% |
| Monomeric | 282/614 | 282/426 | 64.59% | 62.43–68.34% |
| Experimental success | 269/614 | 269/614 | 42.17% | 39.68–48.19% |

The solubility observations are conditional on recorded expression. There are 462 jointly positive annotations, 79 expressed but insoluble proteins, 56 negative expression records without a solubility observation and 17 records with neither label. These counts cannot quantify soluble yield. Only ten studies contribute observed monomeric-state results.

The measurement definitions follow the original assays. A thermal transition, folding free energy and structural confidence have distinct interpretations, as illustrated by [Tsuboyama et al. (2023)](https://doi.org/10.1038/s41586-023-06328-6) and [Abramson et al. (2024)](https://doi.org/10.1038/s41586-024-07487-w). For assessment of independent units and potential leakage, see [Lazic et al. (2018)](https://doi.org/10.1371/journal.pbio.2005282), [Walsh et al. (2021)](https://doi.org/10.1038/s41592-021-01205-4) and [Kapoor and Narayanan (2023)](https://doi.org/10.1016/j.patter.2023.100804).
