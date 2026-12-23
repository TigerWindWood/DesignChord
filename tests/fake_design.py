"""CLI fixtures for file-format testing. No design model or weights are used."""

import argparse
import sys
from pathlib import Path

import gemmi

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from designchord.demo import synthetic_cif

mode = sys.argv[1]
if mode == "rf":
    opts = dict(arg.split("=", 1) for arg in sys.argv[2:])
    assert opts["contigmap.contigs"] == "[6-6]"
    for i in range(int(opts["inference.num_designs"])):
        p = Path(opts["inference.output_prefix"] + f"_{i}.pdb")
        synthetic_cif(p.with_suffix(".cif"), {"A": "ACDEFG"})
        gemmi.read_structure(str(p.with_suffix(".cif"))).write_pdb(str(p))
else:
    parser = argparse.ArgumentParser()
    if mode == "mpnn":
        parser.add_argument("--pdb_path", type=Path, required=True)
        parser.add_argument("--out_folder", type=Path, required=True)
        parser.add_argument("--num_seq_per_target", type=int, required=True)
        args = parser.parse_args(sys.argv[2:])
        assert args.pdb_path.is_file()
        output = args.out_folder / "seqs" / (args.pdb_path.stem + ".fa")
        output.parent.mkdir()
        count = args.num_seq_per_target
        native = ">native\nACDEFG\n"
    else:
        assert mode == "if1"
        parser.add_argument("pdb", type=Path)
        parser.add_argument("--chain", required=True)
        parser.add_argument("--outpath", type=Path, required=True)
        parser.add_argument("--num-samples", type=int, required=True)
        args = parser.parse_args(sys.argv[2:])
        assert args.pdb.is_file() and args.chain == "A"
        count = args.num_samples
        output = args.outpath
        native = ""
    output.write_text(native + "".join(f">sample_{i}\nGACDEF\n" for i in range(count)))
