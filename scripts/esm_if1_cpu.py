"""Run a local fair-esm 2.0.0 ESM-IF1 checkpoint on the CPU with the standard FASTA interface."""

import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdb")
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--chain", required=True)
    parser.add_argument("--outpath", type=Path, required=True)
    parser.add_argument("--num-samples", type=int, default=1)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    if args.num_samples < 1:
        parser.error("Expected a positive sample count")
    if not args.checkpoint.is_file():
        parser.error("Expected a local ESM-IF1 checkpoint")

    import esm
    import esm.inverse_folding
    import torch

    coords, template = esm.inverse_folding.util.load_coords(args.pdb, args.chain)
    # The original IF1 checkpoint stores the model configuration in argparse.Namespace.
    with torch.serialization.safe_globals([argparse.Namespace]):
        data = torch.load(args.checkpoint, map_location="cpu", weights_only=True)
    if "invariant_gvp" not in data["args"].arch:
        raise ValueError("Expected ESM-IF1 weights")
    model, _ = esm.pretrained.load_model_and_alphabet_core(
        "esm_if1_gvp4_t16_142M_UR50", {"args": data["args"], "model": data["model"]}
    )
    del data
    model.eval()
    torch.manual_seed(args.seed)
    args.outpath.parent.mkdir(parents=True, exist_ok=True)
    with torch.inference_mode(), args.outpath.open("x", encoding="utf-8") as out:
        for i in range(args.num_samples):
            seq = model.sample(coords)
            if len(seq) != len(template) or set(seq) - set("ACDEFGHIKLMNPQRSTVWYX"):
                raise ValueError("ESM-IF1 returned a sequence with invalid length or tokens")
            out.write(f">esm_if1_{i + 1} seed={args.seed}\n{seq}\n")


if __name__ == "__main__":
    main()
