"""Local inference adapters with a shared stereo WAV and progress contract."""

import argparse
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path


RATE = 44100
BLOCK = RATE * 8
FFT_SIZE, HOP = 2048, 441
SIX_STEMS = ("guitar", "bass", "drums", "vocals", "piano", "other")


@dataclass(frozen=True)
class Model:
    label: str
    files: tuple[str, ...]
    stems: tuple[str, ...]
    experimental: bool = False
    cuda_only: bool = False


MODELS = {
    "bs-roformer-6s": Model("BS-RoFormer-SW · 6 pistas", ("bs-roformer-6s.ckpt", "bs-roformer-6s.yaml"),
                            SIX_STEMS, cuda_only=True),
    "mel-guitar-torch": Model("Mel-Band RoFormer · Becruily", ("becruily_guitar.ckpt", "config_guitar_becruily.yaml"),
                            ("guitar",), cuda_only=True),
    "demucs-6s": Model("HTDemucs · 6 pistas", ("htdemucs_6s.onnx", "htdemucs_6s.json"), SIX_STEMS),
    "demucs-6s-cpu": Model("HTDemucs · 6 pistas", ("htdemucs_6s.onnx", "htdemucs_6s.json"), SIX_STEMS),
    "mel-guitar": Model("Mel-Band RoFormer · ONNX experimental", ("becruily_guitar_8s.fp16.onnx",), ("guitar",), True),
}


def load_audio(path: Path, *, start=0, seconds=None):
    import numpy as np
    import soundfile as sf

    with sf.SoundFile(path) as file:
        rate = file.samplerate
        file.seek(round(start * rate))
        audio = file.read(-1 if seconds is None else round(seconds * rate), dtype="float32", always_2d=True)
    if not len(audio) or not 1 <= audio.shape[1] <= 2:
        raise ValueError("Se requiere audio mono o estéreo.")
    if rate != RATE:
        from math import gcd
        from scipy.signal import resample_poly

        divisor = gcd(rate, RATE)
        audio = resample_poly(audio, RATE // divisor, rate // divisor, axis=0)
    return np.repeat(audio, 2, axis=1) if audio.shape[1] == 1 else audio


class MelGuitar:
    def __init__(self, path: Path, device: str, threads: int):
        import numpy as np
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        options.log_severity_level = 3
        provider = {"cpu": "CPUExecutionProvider", "cuda": "CUDAExecutionProvider", "directml": "DmlExecutionProvider"}[device]
        if device == "directml":
            options.enable_mem_pattern = False
        providers = [provider] if device == "cpu" else [provider, "CPUExecutionProvider"]
        self.session = ort.InferenceSession(str(path), sess_options=options, providers=providers)
        self.session.disable_fallback()
        if self.session.get_providers()[0] != providers[0]:
            raise RuntimeError(f"No se pudo iniciar {providers[0]} para Mel-Band RoFormer.")
        self.window = np.hanning(FFT_SIZE + 1)[:-1].astype(np.float32)

    def segment(self, audio):
        import numpy as np

        padded = np.pad(audio.T, ((0, 0), (FFT_SIZE // 2, FFT_SIZE // 2)), mode="reflect")
        frames = np.lib.stride_tricks.sliding_window_view(padded, FFT_SIZE, axis=-1)[:, ::HOP]
        spectrum = np.fft.rfft(frames * self.window, axis=-1).astype(np.complex64).transpose(0, 2, 1)
        packed = np.stack((spectrum.real, spectrum.imag), axis=1).reshape(1, 4, FFT_SIZE // 2 + 1, -1)
        result = self.session.run(["guitar_spec"], {"mix_spec": packed})[0][0]
        bins = result[0::2] + 1j * result[1::2]
        frames = np.fft.irfft(bins.transpose(0, 2, 1), n=FFT_SIZE, axis=-1).astype(np.float32) * self.window
        wave = np.zeros_like(padded)
        weight = np.zeros(padded.shape[-1], dtype=np.float32)
        window_squared = self.window ** 2
        for index, frame in enumerate(frames.transpose(1, 0, 2)):
            region = slice(index * HOP, index * HOP + FFT_SIZE)
            wave[:, region] += frame
            weight[region] += window_squared
        middle = slice(FFT_SIZE // 2, FFT_SIZE // 2 + len(audio))
        return (wave[:, middle] / np.maximum(weight[middle], 1e-8)).T

    def separate(self, audio, outputs, progress):
        import numpy as np

        stride = BLOCK // 2
        windows = 1 + (max(0, len(audio) - BLOCK) + stride - 1) // stride
        offsets = range(0, windows * stride, stride)
        window = np.bartlett(BLOCK + 2)[1:-1].astype(np.float32)
        summed = np.zeros_like(audio)
        weights = np.zeros(len(audio), dtype=np.float32)
        for index, offset in enumerate(offsets, start=1):
            part = audio[offset:offset + BLOCK]
            padded = np.pad(part, ((0, BLOCK - len(part)), (0, 0)))
            isolated = self.segment(padded)[:len(part)]
            region = slice(offset, offset + len(part))
            summed[region] += isolated * window[:len(part), None]
            weights[region] += window[:len(part)]
            progress(index, len(offsets))
        outputs["guitar"].write(summed / weights[:, None])


class Demucs:
    def __init__(self, path: Path, device: str, threads: int):
        from demucs_onnx.separator import Separator, SeparatorOptions

        self.model = Separator(str(path), SeparatorOptions(device=device, threads=threads, batch=1, pipeline=False))
        if str(self.model.device) != device:
            raise RuntimeError(f"HTDemucs no inició en {device}.")

    def separate(self, audio, outputs, progress):
        channels = {stem: self.model.sources.index(stem) for stem in outputs}

        def write(_offset, block):
            for name, file in outputs.items():
                file.write(block[channels[name]].T)

        self.model.separate(audio.T, sink=write, progress=progress)


class TorchRoformer:
    def __init__(self, path: Path, config_name: str, device: str, threads: int):
        from functools import partial
        from unittest.mock import patch

        import torch
        import yaml
        from audio_separator.separator.uvr_lib_v5.roformer import bs_roformer, mel_band_roformer

        torch.set_num_threads(threads)
        with (path.parent / config_name).open(encoding="utf-8") as file:
            settings = yaml.load(file, Loader=yaml.FullLoader)
        config = settings["model"]
        if "freqs_per_bands" in config:
            self.model = bs_roformer.BSRoformer(**config)
        else:
            # Audio Separator 0.49.1 accepts this setting but omits it when building the Mel masks.
            make_mask = partial(mel_band_roformer.MaskEstimator, mlp_expansion_factor=config["mlp_expansion_factor"])
            with patch.object(mel_band_roformer, "MaskEstimator", make_mask):
                self.model = mel_band_roformer.MelBandRoformer(**config, match_input_audio_length=True)
        self.model.load_state_dict(torch.load(path, map_location="cpu", weights_only=True))
        self.model.to(device).eval()
        self.device = device
        self.hop = config["stft_hop_length"]
        self.block = self.hop * 600
        training = settings["training"]
        self.stems = ([training["target_instrument"]] if training["target_instrument"] else training["instruments"])
        self.stems = [stem.lower() for stem in self.stems]

    def separate(self, audio, outputs, progress):
        import numpy as np
        import torch

        stride = self.block // 2
        count = 1 + (max(0, len(audio) - self.block) + stride - 1) // stride
        window = np.hamming(self.block).astype(np.float32)
        channels = {stem: self.stems.index(stem) for stem in outputs}
        previous = None
        with torch.inference_mode(), torch.autocast(self.device, enabled=self.device == "cuda"):
            for index in range(count):
                part = audio[index * stride:index * stride + self.block]
                tensor = torch.from_numpy(np.ascontiguousarray(part.T)).unsqueeze(0).to(self.device)
                if len(self.stems) > 1:
                    tensor = torch.nn.functional.pad(tensor, (0, -len(part) % self.hop))
                block = self.model(tensor).reshape(len(self.stems), 2, -1).float().cpu().numpy()
                block = block.transpose(2, 0, 1)[:len(part)]
                if previous is not None:
                    overlap = len(previous)
                    first, second = window[stride:stride + overlap, None, None], window[:overlap, None, None]
                    block[:overlap] = (previous * first + block[:overlap] * second) / (first + second)
                end = len(block) if index + 1 == count else stride
                for stem, channel in channels.items():
                    outputs[stem].write(block[:end, channel])
                previous = block[end:]
                progress(index + 1, count)


def load_engine(model: str, directory: Path, device: str, threads: int):
    path = directory / MODELS[model].files[0]
    if model in {"bs-roformer-6s", "mel-guitar-torch"}:
        return TorchRoformer(path, MODELS[model].files[1], device, threads)
    if device == "cuda":
        import onnxruntime as ort

        if hasattr(ort, "preload_dlls"):
            ort.preload_dlls()
    cls = MelGuitar if model == "mel-guitar" else Demucs
    return cls(path, device, threads)


def run_engine(engine, source: Path, directory: Path, stems: tuple[str, ...], progress, *, start=0, seconds=None):
    import soundfile as sf
    from contextlib import ExitStack

    audio = load_audio(source, start=start, seconds=seconds)
    directory.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        outputs = {stem: stack.enter_context(sf.SoundFile(directory / f"{stem}.wav", "w", RATE, 2, "PCM_16"))
                   for stem in stems}
        engine.separate(audio, outputs, progress)
    return len(audio) / RATE


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--device", choices=("cpu", "cuda", "directml"), default="cpu")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--stems", nargs="+", default=["guitar"])
    args = parser.parse_args()
    if not set(args.stems).issubset(MODELS[args.model].stems):
        parser.error("Modelo incompatible con las pistas solicitadas.")
    os.environ.setdefault("OMP_NUM_THREADS", str(args.threads))
    start = time.perf_counter()
    engine = load_engine(args.model, args.models, args.device, args.threads)
    ready = time.perf_counter()
    print(json.dumps({"load": ready - start}), flush=True)
    duration = run_engine(engine, args.source, args.output, tuple(args.stems),
                          lambda done, total: print(json.dumps({"done": done, "total": total}), flush=True))
    print(json.dumps({"duration": duration, "processing": time.perf_counter() - ready}), flush=True)


if __name__ == "__main__":
    main()
