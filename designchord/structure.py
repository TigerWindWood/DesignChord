"""C-alpha identity checks and reference-backbone comparison."""

from pathlib import Path

import gemmi
import numpy as np
import zstandard

from .io import check


def contents(path):
    path = Path(path)
    if path.suffix == ".zst":
        try:
            with path.open("rb") as f, zstandard.ZstdDecompressor().stream_reader(f) as reader:
                return reader.read()
        except zstandard.ZstdError as exc:
            raise ValueError(f"{path.name}: invalid zstd stream") from exc
    return path.read_bytes()


def chains(path, require_confidence=False):
    path = Path(path)
    if path.name.endswith((".cif", ".cif.zst", ".mmcif")):
        doc = gemmi.cif.read_string(contents(path))
        block = doc.sole_block()
        if require_confidence:
            check(
                block.find_values("_atom_site.B_iso_or_equiv"),
                f"{path.name}: missing CA confidence",
            )
        model = gemmi.make_structure_from_block(block)
    else:
        model = gemmi.read_structure(str(path))
    check(len(model) == 1, f"{path.name}: expected one coordinate model")
    result = {}
    for chain in model[0]:
        seq, pos, conf = [], [], []
        for res in chain:
            info = gemmi.find_tabulated_residue(res.name)
            if not info.is_amino_acid():
                continue
            atoms = [a for a in res if a.name == "CA"]
            check(atoms, f"{path.name}: residue {res.seqid} has no CA")
            a = max(atoms, key=lambda atom: atom.occ)
            seq.append(info.one_letter_code.strip().upper() or "X")
            pos.append([a.pos.x, a.pos.y, a.pos.z])
            conf.append(a.b_iso)
        if not pos:
            continue
        check(chain.name and chain.name not in result, f"{path.name}: ambiguous chain ID")
        check(np.isfinite(pos).all(), f"{path.name}: non-finite coordinates")
        result[chain.name] = ("".join(seq), np.array(pos), np.array(conf))
    check(result, f"{path.name}: no protein coordinates")
    return result


def one_chain(path):
    data = chains(path)
    check(len(data) == 1, f"{path}: reference backbones must have one protein chain")
    return next(iter(data.items()))


def rmsd(moving, fixed):
    """Proper Kabsch rotation, with matching residues in polymer order."""
    check(moving.shape == fixed.shape and len(moving) >= 3, "CA counts differ or too short")
    a, b = moving - moving.mean(axis=0), fixed - fixed.mean(axis=0)
    u, _, vt = np.linalg.svd(a.T @ b)
    if np.linalg.det(u @ vt) < 0:
        u[:, -1] *= -1
    delta = a @ (u @ vt) - b
    return float(np.sqrt(np.mean(np.sum(delta * delta, axis=1))))


def inspect(path, proteins):
    observed = chains(path, require_confidence=True)
    check(set(observed) == set(proteins), f"{path.name}: chain IDs do not match input")
    for name, sequence in proteins.items():
        check(observed[name][0] == sequence, f"{path.name}: sequence mismatch for chain {name}")
    plddt = np.concatenate([c[2] for c in observed.values()])
    check(
        np.isfinite(plddt).all() and (plddt >= 0).all() and (plddt <= 100).all(),
        f"{path.name}: invalid CA confidence",
    )
    return observed, float(plddt.mean())
