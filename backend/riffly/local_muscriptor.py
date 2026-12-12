"""Offline CUDA inference for locally licensed MuScriptor checkpoints."""
import json
from pathlib import Path
import sys
from unittest.mock import patch

from .providers import pitch_range

SIZES = ("medium", "large")
GUITARS = ["acoustic_guitar", "clean_electric_guitar", "distorted_electric_guitar"]


def weights(directory, size):
    if size not in SIZES:
        raise ValueError("Tamaño de MuScriptor no válido.")
    return directory / f"muscriptor-{size}" / "model.safetensors"


def available(directory, size):
    path = weights(directory, size)
    return path.is_file() and path.with_name("config.json").is_file()


def load_model(directory, size):
    import torch
    from muscriptor import TranscriptionModel
    from safetensors.torch import load_file

    path = weights(directory, size)
    if not available(directory, size):
        raise FileNotFoundError("Faltan los pesos o la configuración de MuScriptor.")
    torch.set_num_threads(3)
    # Loading a second FP32 copy on CUDA would exhaust an 8 GiB card.
    # This module runs in a dedicated subprocess, never in the API server.
    with patch("muscriptor.transcription_model.load_file", lambda path, device: load_file(path, device="cpu")):
        return TranscriptionModel.load_model(path, device="cuda", dtype="float16")


def detect(model, audio, duration, *, guitars_only=False, progress=None):
    from muscriptor import NoteEndEvent
    from muscriptor.events import ProgressEvent

    notes = []
    for event in model.transcribe(audio, instruments=GUITARS if guitars_only else None):
        if isinstance(event, ProgressEvent) and progress:
            progress(event.completed / max(1, event.total))
        if not isinstance(event, NoteEndEvent):
            continue
        onset = event.start_event
        end = min(duration, event.end_time)
        if onset.instrument == "drums" or onset.pitch not in pitch_range("guitar"):
            continue
        if 0 <= onset.start_time < end:
            notes.append({"pitch": onset.pitch, "start": onset.start_time, "end": end,
                          "instrument": onset.instrument})
    return sorted(notes, key=lambda note: note["start"])


if __name__ == "__main__":
    from .ensemble import apply_consensus

    audio, result, duration, size, directory = sys.argv[1:]
    model = load_model(Path(directory), size)
    data = json.loads(Path(result).read_text())
    status = Path(result).with_suffix(".progress")

    def progress(fraction):
        status.write_text(str(round(100 * fraction)))

    apply_consensus(data, detect(model, audio, float(duration), progress=progress))
    Path(result).write_text(json.dumps(data))
