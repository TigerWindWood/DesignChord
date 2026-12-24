"""Calculate Cα RMSD for each predicted structure relative to each reference conformer."""

import argparse
import statistics
from pathlib import Path

import gemmi
import numpy as np

from designchord.io import check, table
from designchord.structure import one_chain, rmsd


def conformers(path):
    structure = gemmi.read_structure(str(path))
    check(len(structure) >= 2, "Expected a multi-model reference PDB or mmCIF")
    reference = None
    for index, model in enumerate(structure, 1):
        labels, coords = [], []
        for chain in model:
            for res in chain:
                if not gemmi.find_tabulated_residue(res.name).is_amino_acid():
                    continue
                atoms = [a for a in res if a.name == "CA"]
                check(atoms, f"Missing CA in conformer {index} at {res.seqid}")
                pos = max(atoms, key=lambda a: a.occ).pos
                labels.append((chain.name, str(res.seqid), res.name))
                coords.append([pos.x, pos.y, pos.z])
        check(len({r[0] for r in labels}) == 1, "Expected one protein chain per conformer")
        check(len({r[1] for r in labels}) == len(labels), "Duplicate reference residue IDs")
        check(len(labels) >= 3 and np.isfinite(coords).all(), "Invalid reference coordinates")
        if reference is None:
            reference = labels
        check(reference == labels, f"Residue identities or order differ in conformer {index}")
        yield np.asarray(coords)


def compare(ensemble, models, output):
    refs = list(conformers(ensemble))
    check(len({m.name for m in models}) == len(models) > 0, "Use unique model filenames")
    summaries, rows = [], []
    for model in models:
        _, (_, xyz, _) = one_chain(model)
        values = [rmsd(xyz, ref) for ref in refs]
        rows.extend(
            dict(model=model.name, conformer=i, ca_rmsd_angstrom=round(v, 5))
            for i, v in enumerate(values, 1)
        )
        summaries.append(
            dict(
                model=model.name,
                n=len(refs),
                nearest=values.index(min(values)) + 1,
                min_A=round(min(values), 5),
                median_A=round(statistics.median(values), 5),
                max_A=round(max(values), 5),
            )
        )
    output.mkdir(parents=True, exist_ok=False)
    table(output / "per_conformer.tsv", "model conformer ca_rmsd_angstrom", rows)
    table(output / "summary.tsv", "model n nearest min_A median_A max_A", summaries)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ensemble", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("models", nargs="+", type=Path)
    args = parser.parse_args()
    compare(args.ensemble, args.models, args.out)


if __name__ == "__main__":
    main()
