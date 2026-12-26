# Consensus and uncertainty

[Overview](../README.md) · [Synthetic example](../designchord/checks/synthetic_agreement.tsv) · [Published estimates](../designchord/checks/prosperi.tsv)

Do models that repeat their own judgments also agree with each other?
The offline report compares **within-model κ** across repeated judgments with
**between-model κ** for two configurations judging the same items. It takes
study-level estimates as input. It does not read model outputs, compute κ
from raw observations, score sites or rank sequences.

## Run a report

Each command writes a new directory. Open its `index.html` locally. The report
defaults to English and supports Chinese with `--lang zh`. Both examples ship
with the package and run without model installations or network access.

```bash
python -m designchord consensus --synthetic --lang zh -o runs/consensus-synthetic
python -m designchord consensus --demo -o runs/consensus-published
python -m designchord consensus --input summaries.tsv -o runs/consensus-archive
```

The synthetic example uses fixed, fictional values. A and B each repeat their
own judgments consistently (κ of 0.90 and 0.88), yet their mutual agreement
falls below chance (−0.70). A and C agree more often than chance (0.76).
The A–D comparison has a reported mean and SD of zero. The B–D comparison
is missing. D has a within-model mean of zero with no reported SD.

## Read the figures

- For panels of 3 to 20 configurations, a matrix shows within-model means on
  its outlined diagonal and between-model means elsewhere. Each pair appears
  twice by symmetry but counts once for coverage. A dash marks an absent pair.
- Dots give mean κ. A value of 1 indicates perfect agreement and 0 indicates
  chance-level agreement. Negative values indicate less agreement than expected
  by chance. Agreement alone cannot establish accuracy.
- Whiskers extend one reported standard deviation (SD) in each direction.
  They describe dispersion and may extend beyond the possible range of κ.
  They do not give confidence intervals or uncertainty for individual judgments.
  Use the checkboxes to hide or show SDs and any reference comparisons.
- For each reported pair, the two Δκ columns subtract the pair's mean κ
  from the within-model mean of the left and right configuration respectively.
  Differences can range from −2 to 2. The reported SDs alone cannot establish
  the uncertainty of a paired difference.

`summary.json` preserves all estimates, the number of possible pairs, missing
SD count, differences, source type and input SHA-256. `contrasts.tsv` gives
one row per reported pair, in input order. Unreported pairs stay absent.

## Supply archived summaries

Give `--input` a UTF-8 TSV with these five columns in order. Use one panel
with a common item set, response categories, κ definition and study conditions.
The caller must check comparability across rows.

| Column | Meaning |
| --- | --- |
| `kind` | `within`, `between` or `reference` |
| `left` | Configuration ID |
| `right` | A different configuration ID for `between`. Leave empty otherwise. |
| `mean_kappa` | Finite mean κ from −1 to 1 |
| `sd` | Reported standard deviation from 0 to 2. Leave empty for missing SD. |

IDs use up to 120 ASCII letters, digits, periods, dashes or underscores and
start with a letter or digit. Include one `within` estimate per configuration
and at least one `between` pair. Each unordered pair can occur only once.
Up to one `reference` row per configuration may describe agreement with a
common reference. Only the bundled published example carries a study citation.

The [site consensus report](site-consensus.md) uses a different archive.
Anonymous counts by coverage cannot recover repeated judgments for each model
or comparisons for specific pairs. Its bounds describe missing information
about full-panel agreement and cannot be converted into these κ estimates.

## Published example

[Prosperi et al., *npj Digital Medicine* (2026)](https://doi.org/10.1038/s41746-026-02771-7)
reported Fleiss’ κ using Conger’s exact procedure. The example transcribes
five means and SDs from [Figures 1–2 and Results](https://pmc.ncbi.nlm.nih.gov/articles/PMC13562555/)
for 60 questions in the context-simple condition, with five rounds per configuration.

| Configuration or pair | Mean κ | SD |
| --- | ---: | ---: |
| GPT-4o on NavigatorAI, repeated | 0.77 | 0.03 |
| Llama-3.3-70B-Instruct in batch mode, repeated | 0.96 | 0.03 |
| Between these configurations | 0.44 | 0.11 |
| GPT-4o vs. original answers | 0.39 | 0.06 |
| Llama vs. original answers | 0.15 | 0.02 |

The within-minus-between differences are 0.33 and 0.52. The two models ran
on different platforms. Models also generated the original answers, so the
reference comparisons provide no independent validation. These values
illustrate the display only. They provide no evidence about protein sequence generation models.
