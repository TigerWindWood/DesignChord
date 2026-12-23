"""Run a local fair-esm 2.0.0 ESM-IF1 checkpoint on the CPU with the standard FASTA interface."""

import argparse
import hashlib
from pathlib import Path

# SHA-256 of the original esm_if1_gvp4_t16_142M_UR50.pt release.
IF1_SHA256 = "be4ba36edec22a9bfaa4946ff6b2815f1f19d8a3d7e0eada8b796d5a0eae9fd4"


def read_weights(torch, path):
    """Keep deserialization restricted, including on a shared PyTorch 2.4 installation."""
    options = dict(map_location="cpu", weights_only=True)
    api = torch.serialization
    if hasattr(api, "safe_globals"):
        with api.safe_globals([argparse.Namespace]):
            return torch.load(path, **options)
    # Older releases provide only process-wide helpers. This CLI runs in its own process.
    if not all(hasattr(api, f"{op}_safe_globals") for op in ("get", "add", "clear")):
        raise RuntimeError("Use a newer PyTorch with safe_globals support")
    with path.open("rb") as source:
        h = hashlib.sha256()
        for block in iter(lambda: source.read(1024 * 1024), b""):
            h.update(block)
        if h.hexdigest() != IF1_SHA256:
            raise ValueError("Legacy PyTorch requires the original ESM-IF1 checkpoint")
        source.seek(0)
        previous = list(api.get_safe_globals())
        try:
            api.clear_safe_globals()
            api.add_safe_globals([argparse.Namespace])
            return torch.load(source, **options)
        finally:
            api.clear_safe_globals()
            api.add_safe_globals(previous)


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
    data = read_weights(torch, args.checkpoint)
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
