"""Fetch two CC BY 4.0 GuitarSet excerpts and their note references on demand."""
import json
import sys
from pathlib import Path

import httpx
import soundfile as sf

OPEN_STRINGS_LOW_TO_HIGH = (40, 45, 50, 55, 59, 64)


def fetch(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    references = {}
    with httpx.Client(timeout=40, follow_redirects=True) as client:
        response = client.get("https://datasets-server.huggingface.co/rows", params={
            "dataset": "jhartquist/guitarset", "config": "default", "split": "train", "offset": 0, "length": 2,
        })
        response.raise_for_status()
        for index, row in enumerate(response.json()["rows"]):
            entry = row["row"]
            duration = 10
            name = f"guitarset{index}"
            audio = client.get(entry["audio_mono_mic"][0]["src"])
            audio.raise_for_status()
            raw = folder / f"{name}-source.wav"
            raw.write_bytes(audio.content)
            with sf.SoundFile(raw) as stream:
                waveform = stream.read(int(duration * stream.samplerate))
                sf.write(folder / f"{name}.wav", waveform, stream.samplerate)
            raw.unlink()
            notes = []
            for note in entry["notes"]:
                pitch, string = round(note["midi"]), note["string"]
                if 0 <= string <= 5 and 0 <= note["onset_s"] < duration:
                    fret = pitch - OPEN_STRINGS_LOW_TO_HIGH[string]
                    if 0 <= fret <= 24:
                        notes.append(dict(pitch=pitch, start=note["onset_s"], end=min(note["offset_s"], duration),
                                          string=6-string, fret=fret, bend=0))
            references[name] = dict(track="guitar", notes=sorted(notes, key=lambda note: note["start"]),
                                    duration=duration, evaluate_bends=False, track_id=entry["track_id"],
                                    reference_bpm=entry["tempo_bpm"])
    (folder / "reference.json").write_text(json.dumps(references, indent=2), encoding="utf-8")


if __name__ == "__main__":
    fetch(Path(sys.argv[1]))
