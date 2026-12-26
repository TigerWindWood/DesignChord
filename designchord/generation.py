"""Adapters for testing external backbone and sequence generation models."""

from .io import check, command, fasta, fields, invoke, positive, resolve
from .structure import one_chain


def propose(cfg, root, stage):
    fields(cfg, "backbones rfdiffusion engines", "generation")
    paths = [resolve(root, x) for x in cfg.get("backbones", [])]
    work = stage / "generation"
    work.mkdir()
    if "rfdiffusion" in cfg:
        rf = cfg["rfdiffusion"]
        fields(rf, "command cwd count length", "rfdiffusion")
        length = positive(rf["length"], "length")
        count = positive(rf["count"], "count")
        generated = work / "generated"
        generated.mkdir()
        args = command(rf["command"], root) + [
            f"contigmap.contigs=[{length}-{length}]",
            f"inference.output_prefix={generated / 'fold'}",
            f"inference.num_designs={count}",
        ]
        invoke(args, resolve(root, rf.get("cwd", ".")), work / "backbones.log")
        new = sorted(generated.glob("fold_*.pdb"))
        check(len(new) == count, "RFdiffusion returned an unexpected number of PDBs")
        for path in new:
            check(len(one_chain(path)[1][0]) == length, f"Unexpected length in {path.name}")
        paths.extend(new)
    check(
        paths and cfg.get("engines"),
        "Supply backbones or rfdiffusion and at least one sequence generation model",
    )
    for i, pdb in enumerate(paths):
        check(pdb.suffix.lower() == ".pdb", f"Expected a PDB backbone: {pdb}")
        chain, (native, _, _) = one_chain(pdb)
        for j, engine in enumerate(cfg["engines"]):
            fields(engine, "name command cwd count", "engine")
            name = engine["name"]
            count = positive(engine.get("count", 1), "sequence count")
            dest = work / f"backbone_{i:04d}" / f"{j:02d}"
            dest.mkdir(parents=True)
            args = command(engine["command"], root)
            if name == "proteinmpnn":
                args += [
                    "--pdb_path",
                    str(pdb),
                    "--out_folder",
                    str(dest),
                    "--num_seq_per_target",
                    str(count),
                ]
                output = dest / "seqs" / (pdb.stem + ".fa")
            elif name == "esm_if1":
                output = dest / "sequences.fasta"
                args += [
                    str(pdb),
                    "--chain",
                    chain,
                    "--num-samples",
                    str(count),
                    "--outpath",
                    str(output),
                ]
            else:
                raise ValueError(f"Unsupported sequence generation model {name}")
            invoke(args, resolve(root, engine.get("cwd", ".")), dest / "engine.log")
            records = list(fasta(output))
            # ProteinMPNN includes a native input record before its sampled sequences.
            if name == "proteinmpnn":
                check(len(records) == count + 1, "Expected ProteinMPNN native record and samples")
                records = records[1:]
            check(
                len(records) == count, f"{name} returned {len(records)} sequences, expected {count}"
            )
            for k, (label, seq) in enumerate(records):
                check(len(seq) == len(native), f"{name} length differs from {pdb.name}")
                yield name, f"b{i:04d}_e{j:02d}_s{k:04d}", seq, pdb, label
