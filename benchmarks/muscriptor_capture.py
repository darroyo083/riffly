"""Capture local MuScriptor variants using the CUDA image and read-only weights."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import soundfile as sf
import torch

from riffly.local_muscriptor import SIZES, detect, load_model


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("size", choices=SIZES)
    parser.add_argument("folder", type=Path, nargs="+")
    parser.add_argument("--models", type=Path, default=Path("/app/models"))
    parser.add_argument("--guitar-only", action="store_true")
    args = parser.parse_args()
    start = perf_counter()
    model = load_model(args.models, args.size)
    print("load", args.size, perf_counter()-start, torch.cuda.max_memory_allocated()/2**20, flush=True)
    label = args.size + ("-guitar" if args.guitar_only else "-auto")
    for folder in args.folder:
        for path in sorted(folder.glob("*.wav")):
            output = path.with_suffix(f".{label}.json")
            if output.exists():
                continue
            torch.cuda.reset_peak_memory_stats()
            start = perf_counter()
            notes = detect(model, path, sf.info(path).duration, guitars_only=args.guitar_only)
            timing = dict(seconds=perf_counter()-start, peak=torch.cuda.max_memory_allocated()/2**20)
            output.write_text(json.dumps({"notes": notes, **timing}), encoding="utf-8")
            print(path.name, label, len(notes), timing, flush=True)


if __name__ == "__main__":
    main()
