"""Replay the released SynthTab graph and optionally train its final fret head."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import librosa
import numpy as np
import torch
from torch import nn

SAMPLE_RATE = 22050
HOP = 512
OPEN_PITCHES = (40, 45, 50, 55, 59, 64)
SILENCE = 20


class TabCNN(nn.Module):
    """Container for the serialized SynthTab layers."""


class SoftmaxGroups(nn.Module):
    """Container for the serialized final linear layer."""


class GuitarProfile:
    """Minimal class for the stored instrument metadata."""


def load_model(path, device):
    numpy_dtypes = (np.dtypes.Int64DType, np.dtypes.Float64DType, np.dtypes.Float32DType)
    allowed = [
        (TabCNN, "tabcnn.TabCNN"),
        (SoftmaxGroups, "amt_tools.models.common.SoftmaxGroups"),
        (GuitarProfile, "amt_tools.tools.instrument.GuitarProfile"),
        (np._core.multiarray.scalar, "numpy.core.multiarray.scalar"),
        np.dtype, *numpy_dtypes, nn.Sequential, nn.Conv2d, nn.Linear, nn.ReLU, nn.Dropout, nn.MaxPool2d,
    ]
    with torch.serialization.safe_globals(allowed):
        return torch.load(path, weights_only=True, map_location=device).eval()


@torch.no_grad()
def embed(model, path, device):
    audio, _ = librosa.load(path, sr=SAMPLE_RATE)
    cqt = np.abs(librosa.cqt(audio, sr=SAMPLE_RATE, hop_length=HOP, n_bins=192, bins_per_octave=24))
    features = 1 + librosa.amplitude_to_db(cqt, ref=np.max) / 80
    windows = np.lib.stride_tricks.sliding_window_view(np.pad(features, ((0, 0), (4, 4))), 9, axis=1)
    windows = windows.transpose(1, 0, 2)
    chunks = []
    for offset in range(0, len(windows), 64):
        x = torch.from_numpy(windows[offset:offset + 64, None].copy()).to(device)
        chunks.append(model.dense[:-1](model.conv(x).flatten(1)).cpu())
    return torch.cat(chunks), len(audio) / SAMPLE_RATE


def frame_targets(notes, frames):
    target = np.full((frames, 6), SILENCE, dtype=np.int64)
    for note in notes:
        if not 0 <= note["fret"] < SILENCE:
            continue
        begin = max(0, round(note["start"] * SAMPLE_RATE / HOP))
        end = min(frames, max(begin + 1, round(note["end"] * SAMPLE_RATE / HOP)))
        target[begin:end, 6 - note["string"]] = note["fret"]
    return torch.from_numpy(target)


def train_head(model, folder, device):
    data = []
    targets = []
    for ref in sorted(folder.glob("*.reference.json")):
        wav = ref.with_name(ref.name.replace(".reference.json", ".wav"))
        features, _ = embed(model, wav, device)
        targets.append(frame_targets(json.loads(ref.read_text(encoding="utf-8"))["notes"], len(features)))
        data.append(features)
    if not data:
        raise ValueError(f"No hay anotaciones de entrenamiento en {folder}")
    features = torch.cat(data).to(device)
    target = torch.cat(targets).to(device)
    head = model.dense[-1].output_layer
    head.train()
    optimizer = torch.optim.AdamW(head.parameters(), lr=3e-4, weight_decay=0.01)
    for epoch in range(8):
        total_loss = 0.0
        for indices in torch.randperm(len(features), device=device).split(256):
            output = head(features[indices]).reshape(-1, SILENCE + 1)
            loss = nn.functional.cross_entropy(output, target[indices].reshape(-1))
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            optimizer.step()
            total_loss += loss.item() * len(indices)
        print(f"epoch={epoch + 1} cross_entropy={total_loss / len(features):.4f}", flush=True)
    head.eval()


def decode(logits, duration):
    frets = logits.reshape(-1, 6, SILENCE + 1).argmax(-1).cpu().numpy()
    notes = []
    for index, pitch in enumerate(OPEN_PITCHES):
        values = np.pad(frets[:, index], (1, 1), constant_values=SILENCE)
        boundaries = np.flatnonzero(values[1:] != values[:-1])
        for begin, end in zip(boundaries[:-1], boundaries[1:]):
            fret = int(values[begin + 1])
            start = begin * HOP / SAMPLE_RATE
            if fret != SILENCE and start < duration:
                notes.append({"pitch": pitch + fret, "string": 6 - index, "fret": fret,
                              "start": start, "end": min(duration, end * HOP / SAMPLE_RATE)})
    return notes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--label", default="synthtab")
    parser.add_argument("--train-on", type=Path)
    args = parser.parse_args()
    torch.manual_seed(17)
    torch.set_num_threads(2)
    device = torch.device("cuda")
    model = load_model(args.checkpoint, device)
    if args.train_on is not None:
        if args.train_on.resolve() == args.folder.resolve():
            parser.error("Use carpetas distintas para ajuste y evaluación.")
        train_head(model, args.train_on, device)
    for wav in sorted(args.folder.glob("*.wav")):
        started = perf_counter()
        features, duration = embed(model, wav, device)
        with torch.no_grad():
            logits = model.dense[-1].output_layer(features.to(device))
        notes = decode(logits, duration)
        report = {"notes": notes, "seconds": perf_counter() - started}
        wav.with_suffix(f".{args.label}.json").write_text(json.dumps(report), encoding="utf-8")
        print(wav.name, len(notes), round(report["seconds"], 2), flush=True)


if __name__ == "__main__":
    main()
