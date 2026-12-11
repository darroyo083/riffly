"""Generate alternative guitar stems for the controlled benchmark mixes."""
import argparse
import gc
import json
from pathlib import Path
from time import perf_counter

from backend.riffly.isolation_engine import load_audio, load_engine, run_engine
from benchmarks.isolation_quality import si_sdr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("models", type=Path)
    args = parser.parse_args()
    import torch

    for model, tag in (("bs-roformer-6s", "bs"), ("mel-guitar-torch", "mel")):
        engine = load_engine(model, args.models, "cuda", 2)
        for mix in sorted(args.folder.glob("*-mix.wav")):
            name = mix.stem.removesuffix("-mix")
            scratch = args.folder / f"{name}-{tag}"
            started = perf_counter()
            run_engine(engine, mix, scratch, ("guitar",), lambda *_: None)
            track = args.folder / f"{name}-{tag}.wav"
            (scratch / "guitar.wav").replace(track)
            scratch.rmdir()
            reference = load_audio(args.folder / f"{name}-dry.wav")
            estimates = {"mix": mix, tag: track}
            print(json.dumps({"input": name, "model": model, "seconds": perf_counter() - started,
                              "si_sdr_db": {key: float(si_sdr(reference, load_audio(path)))
                                            for key, path in estimates.items()}}), flush=True)
        del engine
        gc.collect()
        torch.cuda.empty_cache()


if __name__ == "__main__":
    main()
