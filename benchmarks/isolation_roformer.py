"""Compare locally downloaded RoFormer checkpoints through Audio Separator."""

import argparse
import json
import logging
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from benchmarks.isolation import Resources
from backend.riffly.isolation_engine import load_audio


FILES = {
    "mel-checkpoint": ("becruily_guitar.ckpt", "config_guitar_becruily.yaml", "Guitar"),
    "bs-roformer-6s": ("bs-roformer-6s.ckpt", "bs-roformer-6s.yaml", "guitar"),
    "lead-rhythm": ("lead-rhythm.ckpt", "lead-rhythm.yaml", None),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--models-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", choices=FILES, required=True)
    parser.add_argument("--lengths", nargs="+", default=["15", "30", "60"])
    args = parser.parse_args()
    os.environ.setdefault("TORCH_FORCE_WEIGHTS_ONLY_LOAD", "1")

    import soundfile as sf
    import torch
    import yaml
    from audio_separator.separator import Separator
    from audio_separator.separator.uvr_lib_v5.roformer import mel_band_roformer
    from functools import partial

    if not torch.cuda.is_available():
        raise RuntimeError("Este benchmark compara los checkpoints PyTorch en CUDA.")
    torch.set_num_threads(4)
    checkpoint, config, output_stem = FILES[args.model]
    weights = args.models_dir / checkpoint
    config = args.models_dir / config

    class LocalCheckpoint(Separator):
        def download_model_files(self, model_filename):
            return model_filename, "MDXC", args.model, str(weights), str(config)

    args.output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as temporary:
        start = time.perf_counter()
        separator = LocalCheckpoint(model_file_dir=str(args.models_dir), output_dir=temporary, output_format="WAV",
                                    log_level=logging.WARNING, output_single_stem=output_stem,
                                    normalization_threshold=1, use_soundfile=True, use_autocast=True,
                                    mdxc_params={"batch_size": 1, "override_model_segment_size": True,
                                                 "segment_size": 601, "overlap": 2})
        if args.model in {"mel-checkpoint", "lead-rhythm"}:
            # Audio Separator 0.49.1 accepts this setting but omits it when building the masks.
            with config.open(encoding="utf-8") as file:
                expansion = yaml.load(file, Loader=yaml.FullLoader)["model"]["mlp_expansion_factor"]
            with patch.object(mel_band_roformer, "MaskEstimator",
                              partial(mel_band_roformer.MaskEstimator, mlp_expansion_factor=expansion)):
                separator.load_model(checkpoint)
        else:
            separator.load_model(checkpoint)
        load = time.perf_counter() - start
        print(json.dumps({"model": args.model, "load_seconds": load}), flush=True)
        for label in args.lengths:
            length = None if label == "full" else int(label)
            audio = load_audio(args.source, start=20 if length and len_label(args.source) > length + 20 else 0,
                               seconds=length)
            clip = Path(temporary) / f"{args.model}-{label}.wav"
            sf.write(clip, audio, 44100)
            output = args.output / f"{args.model}-cuda-{label}"
            output.mkdir(exist_ok=True)
            with Resources(True) as resources:
                start = time.perf_counter()
                files = separator.separate(str(clip))
                torch.cuda.synchronize()
                processing = time.perf_counter() - start
            for name in files:
                file = Path(name)
                if not file.is_absolute():
                    file = Path(temporary) / file
                shutil.move(file, output / file.name)
            result = {
                "model": args.model, "device": "cuda-pytorch", "input": args.source.name, "length": label,
                "audio_seconds": len(audio) / 44100, "load_seconds": round(load, 3),
                "processing_seconds": round(processing, 3), "weights_bytes": weights.stat().st_size,
                **resources.summary(),
            }
            line = json.dumps(result)
            print(line, flush=True)
            with (args.output / "results.jsonl").open("a", encoding="utf-8") as file:
                file.write(line + "\n")


def len_label(source):
    import soundfile as sf

    return sf.info(source).duration


if __name__ == "__main__":
    main()
