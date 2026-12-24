"""Verify the archived Cα superposition routine against a second numerical implementation."""

import argparse
import csv
import math
import statistics
import tempfile
from pathlib import Path

import gemmi

from designchord.io import check, digest, table
from scripts.compare_ensemble import compare, conformers

ROOT = Path(__file__).resolve().parents[1]
PANEL = ROOT / "examples/verification/ensembles/entries.tsv"
TOLERANCE = 0.0000051  # The comparison script reports distances to five decimal places.


def read(path):
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle, delimiter="\t"))


def positions(model):
    """Use the deposited Cα coordinates, independently of the DesignChord readers."""
    points = {}
    for chain in model:
        for residue in chain:
            if not gemmi.find_tabulated_residue(residue.name).is_amino_acid():
                continue
            key = (chain.name, str(residue.seqid), residue.name)
            atoms = [a for a in residue if a.name == "CA"]
            check(atoms and key not in points, "Ambiguous residue in reference panel")
            points[key] = max(atoms, key=lambda atom: atom.occ).pos
    check(len(points) >= 3, "Incomplete reference panel")
    return points


def verify(path, models, work):
    structure = gemmi.read_structure(str(path))
    check(len(structure) == models, f"Model count differs for {path.name}")
    if models == 1:
        try:
            list(conformers(path))
        except ValueError as error:
            if "multi-model reference" in str(error):
                return dict(test="single_model_rejected", comparisons=0)
            raise
        raise ValueError(f"{path.name} was accepted as an ensemble")

    query = positions(structure[0])
    expected = []
    for model in list(structure)[1:]:
        other = positions(model)
        check(list(query) == list(other), f"Inconsistent residue labels in {path.name}")
        fit = gemmi.superpose_positions(list(query.values()), list(other.values()))
        check(math.isfinite(fit.rmsd), "Nonfinite reference displacement")
        expected.append(fit.rmsd)

    # Hold the first model out so no comparison is a self-comparison.
    first = gemmi.Structure()
    first.add_model(structure[0].clone())
    del structure[0]
    first.write_pdb(str(work / "first.pdb"))
    structure.write_pdb(str(work / "others.pdb"))
    compare(work / "others.pdb", [work / "first.pdb"], work / "report")
    rows = read(work / "report/per_conformer.tsv")
    check([int(r["conformer"]) for r in rows] == list(range(1, models)), "Conformer mismatch")
    errors = [abs(float(r["ca_rmsd_angstrom"]) - v) for r, v in zip(rows, expected)]
    (summary,) = read(work / "report/summary.tsv")
    check(int(summary["n"]) == len(expected), "Inconsistent summary denominator")
    for field, func in (("min_A", min), ("median_A", statistics.median), ("max_A", max)):
        check(abs(float(summary[field]) - func(expected)) <= TOLERANCE, f"Mismatch in {field}")
    check(all(d <= TOLERANCE for d in errors), f"Numerical mismatch for {path.name}")
    return dict(
        test="ensemble",
        comparisons=len(errors),
        residues=len(query),
        median_A=summary["median_A"],
        max_abs_error_A=f"{max(errors):.10f}",
    )


def run(folder, out):
    results = []
    for row in read(PANEL):
        path = folder / (row["entry"] + ".pdb")
        check(digest(path) == row["sha256"], f"Unrecognized revision of {path.name}")
        with tempfile.TemporaryDirectory() as tmp:
            metrics = verify(path, int(row["models"]), Path(tmp))
        results.append(dict(entry=row["entry"], **metrics))
    out.mkdir(parents=True, exist_ok=False)
    table(
        out / "ensemble_checks.tsv",
        "entry test comparisons residues median_A max_abs_error_A",
        results,
    )
    print(
        f"Verified {len(results)} entries and {sum(x['comparisons'] for x in results)} distances."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Directory of archived PDB files")
    parser.add_argument("--out", type=Path, required=True, help="New output directory")
    args = parser.parse_args()
    run(args.input, args.out)
