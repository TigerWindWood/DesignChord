# Numerical verification across deposited conformational ensembles

This panel tests the calculation of Cα root-mean-square deviation (RMSD) using experimental coordinates from the [Protein Data Bank](https://www.rcsb.org/). The [manifest](entries.tsv) identifies every input by accession, model count and SHA-256 digest. The sample is a convenience panel for software verification. Its composition does not represent the distribution of protein folds.

## Reproduction

From the repository root, place the files named `ENTRY.pdb` in a local directory. The original PDB-format files are available from `https://files.rcsb.org/download/ENTRY.pdb`. The verification program checks the revision of each file before analysis. A changed file requires a separate provenance review.

```bash
python -m scripts.verify_ensembles --input /path/to/pdb-files --out runs/ensemble-check
```

## Statistical unit and comparison

For each of eight solution NMR entries, model 1 serves as the query and is excluded from the reference ensemble. The remaining models supply 249 paired comparisons across the eight entries. Models from the same entry share experimental restraints and cannot be treated as independent proteins. Four additional single-model entries test whether the reader rejects an invalid ensemble.

The program checks that residue identities and positions correspond across models. It compares the distances and summaries reported by the DesignChord singular value decomposition with a separate fit using Gemmi's `superpose_positions` on the deposited coordinates. The tolerance of 0.0000051 Å allows for rounding to five decimal places. Both procedures use Gemmi to parse the coordinate files, so agreement primarily tests the superposition and aggregation steps.

In `ensemble_checks.tsv`, `median_A` measures within-entry conformational dispersion, and `max_abs_error_A` measures the largest discrepancy between the numerical methods. The comparison makes no estimate of sequence generation performance, structure prediction accuracy or experimental stability.
