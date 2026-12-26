# Site consensus in archived counts

[Overview](../README.md) · [Synthetic counts](../examples/verification/site_consensus/mixed.tsv)

How much of a panel's agreement is known when some methods have missing or
ambiguous records? This offline report describes groups of sites in one archive.
It accepts only counts that have already been tabulated. It does not read sequences,
identify positions or methods, generate calls, evaluate candidates or change workflow results.

## Run the example

From a checkout with Python 3.10 or later, choose a new output directory.

```bash
python -m designchord site-consensus --input examples/verification/site_consensus/mixed.tsv \
  --methods 4 --synthetic -o runs/site-report
```

Open `runs/site-report/index.html` locally. The chart and coverage table work offline.
The same directory includes `coverage.tsv` with mutually exclusive counts by coverage
and `summary.json` with the panel size, denominators, fractions and input SHA-256.
The optional `--synthetic` flag labels the report as an example.

## Input contract

Use a single panel of at least two planned methods (`--methods`). Each site belongs to
one row. The caller must ensure the groups are disjoint and include all registered sites,
even those with no reports. Aggregated counts cannot reveal duplicate sites, omitted
groups or mismatched comparisons. A repeated measurement does not add a method.

Supply one UTF-8 TSV row per distinct number of reporting methods. Use these exact headers.

| Column | Meaning |
| --- | --- |
| `reporting` | Number of distinct methods with records, including ambiguous records |
| `sites` | Number of registered sites with this coverage |
| `unanimous` | Sites with a definite common result across all reporting methods |
| `discordant` | Sites with a confirmed difference between at least two reporting methods |

Use nonnegative integers. The two outcome counts are disjoint and cannot exceed
`sites` together. Both must be zero below two reports. At higher coverage the
remainder is unresolved. A conflict within one method alone does not establish
disagreement between methods. The program rejects empty panels and duplicate coverage rows.

## Reading the chart

Only unanimity with full coverage confirms full-panel agreement. Agreement among
a subset leaves the full result unknown. A definite disagreement remains decisive
even if some methods did not report.

For the [100-site synthetic example](../examples/verification/site_consensus/mixed.tsv),
66 sites have full coverage, including 6 unresolved. Of the other 60 fully reported
sites, 40 agree and 20 disagree. The complete-case agreement rate is 40/60 (66.7%).
When this denominator is zero, the HTML shows **Not estimable** and JSON contains `null`.

Across the entire panel, 40 sites agree, 32 disagree and 28 remain unknown. Assigning
none or all of the unknown sites to agreement gives bounds of **40% to 68%**.
These are logical bounds, not a statistical confidence interval. The counts cannot
establish accuracy, method independence or biological validity.

## Checks against the original synthetic examples

Two small frozen count tables record manual checks of the repository's existing synthetic
examples. Corresponding columns are assumed only for these toy examples. Both have six
positions. Neither example contains experimental observations.

| Existing fixture | Archived counts | Panel size | Expected result |
| --- | --- | ---: | --- |
| [Proposals](../examples/proposals.tsv) | [Two methods](../examples/verification/site_consensus/proposals.tsv) | 2 | The repeated method has conflicting records at all six sites. All six remain unresolved. |
| [Demo records](../designchord/demo.py) | [Three methods](../examples/verification/site_consensus/demo.tsv) | 3 | Two unambiguous methods disagree at all six sites. The full-panel agreement rate is zero. |

Use the count table as `--input` with the corresponding panel size and a fresh directory.
The raw examples remain separate from the CLI. The tests verify the frozen counts and
report semantics. They do not reclassify the original records.
