"""Tiny artificial coordinates for an offline file-format demonstration."""

import csv
import math
from pathlib import Path

import gemmi

from .io import check, fingerprint, save
from .plan import prepare
from .results import collect

CODES = dict(
    zip(
        "ACDEFGHIKLMNPQRSTVWYX",
        "ALA CYS ASP GLU PHE GLY HIS ILE LYS LEU MET ASN PRO GLN ARG SER THR VAL TRP TYR UNK".split(),
    )
)


def synthetic_cif(path, proteins, shift=0):
    structure = gemmi.Structure()
    structure.name = "artificial"
    model = gemmi.Model("1")
    for k, (name, sequence) in enumerate(proteins.items()):
        chain = gemmi.Chain(name)
        for i, symbol in enumerate(sequence):
            residue = gemmi.Residue()
            residue.name = CODES[symbol]
            residue.seqid = gemmi.SeqId(i + 1, " ")
            residue.het_flag = "A"
            atom = gemmi.Atom()
            atom.name = "CA"
            atom.element = gemmi.Element("C")
            atom.pos = gemmi.Position(i * 3.5 + shift, math.sin(i), k * 20 + math.cos(i))
            atom.b_iso = 72 + i % 9
            residue.add_atom(atom)
            chain.add_residue(residue)
        model.add_chain(chain)
    structure.add_model(model)
    structure.setup_entities()
    structure.make_mmcif_document().write_file(str(path))


def fixtures(root, job, samples):
    name = job["job"]
    folder = root / name
    folder.mkdir(parents=True)
    (folder / ".synthetic").touch()
    rows = []
    for k, seed in enumerate(job["seeds"]):
        for sample in range(samples):
            suffix = f"seed-{seed}_sample-{sample}"
            sub = folder / suffix
            sub.mkdir()
            prefix = name + "_" + suffix + "_"
            value = round(0.6 + (k % 3) * 0.04 + (sample % 4) * 0.01, 3)
            synthetic_cif(sub / (prefix + "model.cif"), job["proteins"], shift=k + sample)
            save(
                sub / (prefix + "summary_confidences.json"),
                dict(
                    ptm=value,
                    iptm=value if len(job["proteins"]) > 1 else None,
                    ranking_score=value,
                    has_clash=0,
                ),
            )
            rows.append((seed, sample, value))
    with (folder / (name + "_ranking_scores.csv")).open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["seed", "sample", "ranking_score"])
        w.writerows(rows)
    # Include the top-level copy to exercise the 'do not count twice' rule.
    synthetic_cif(folder / (name + "_model.cif"), job["proteins"])


def demo(out):
    out = Path(out).resolve()
    check(not out.exists() or not any(out.iterdir()), "Use a fresh demo directory")
    out.mkdir(parents=True, exist_ok=True)
    synthetic_cif(out / "demo.cif", {"A": "ACDEFG"})
    (out / "proposals.tsv").write_text(
        "method\tid\tsequence\treference\n"
        "method_a\ta1\tACDEFG\tdemo.cif\n"
        "method_a\ta2\tACDEFG\tdemo.cif\n"
        "method_b\tb1\tACDEFG\tdemo.cif\n"
        "method_b\tb2\tGACDEF\tdemo.cif\n"
        "method_c\tc1\tFGACDE\tdemo.cif\n",
        encoding="utf-8",
    )
    save(
        out / "example.json",
        {"sources": [{"path": "proposals.tsv"}], "af3": {"samples": 2, "seeds": [7, 23]}},
    )
    run = out / "run"
    plan = prepare(out / "example.json", run)
    del plan["plan_id"]
    plan["demo"] = True
    plan["plan_id"] = fingerprint(plan)
    save(run / "plan.json", plan)
    for job in plan["jobs"].values():
        fixtures(run / "af3", job, plan["af3"]["samples"])
    return collect(run)
