"""Cache licensed clips, fret references and one remote transcription per clip."""
import argparse
import io
import json
import time
from pathlib import Path

import httpx
import soundfile as sf

from backend.riffly.providers import DEFAULT_MUSCRIPTOR, MuScriptor, ProviderError

OPEN_STRINGS = (40, 45, 50, 55, 59, 64)
GUITARSET_ROWS = (0, 1, 16, 31, 60, 61, 78, 91, 120, 121, 136, 157,
                  180, 181, 198, 215, 240, 241, 258, 275, 300, 301, 318, 335)
EGSET = "https://zenodo.org/api/records/11406378/files/"


def load_json(path, client, url, params=None):
    if not path.exists():
        response = client.get(url, params=params)
        response.raise_for_status()
        path.write_bytes(response.content)
    return json.loads(path.read_text(encoding="utf-8"))


def clip(client, url, path, seconds):
    if not path.exists():
        response = client.get(url)
        response.raise_for_status()
        with sf.SoundFile(io.BytesIO(response.content)) as source:
            data = source.read(int(seconds * source.samplerate), dtype="float32")
            sf.write(path, data, source.samplerate, subtype="PCM_16")
    return sf.info(path).duration


def reference(rows, duration):
    notes = []
    for onset, offset, raw_pitch, string in rows:
        pitch = round(raw_pitch)
        fret = pitch - OPEN_STRINGS[string]
        if 0 <= fret <= 24 and 0 <= onset < min(duration, offset):
            notes.append({"pitch": pitch, "start": onset, "end": min(offset, duration),
                          "string": 6 - string, "fret": fret, "bend": 0})
    return sorted(notes, key=lambda row: row["start"])


def guitarset(folder, client, offset):
    name = f"guitarset-{offset:03}"
    params = {"dataset": "jhartquist/guitarset", "config": "default", "split": "train",
              "offset": offset, "length": 1}
    entry = load_json(folder / f"{name}.json", client, "https://datasets-server.huggingface.co/rows",
                      params)["rows"][0]["row"]
    duration = clip(client, entry["audio_mono_mic"][0]["src"], folder / f"{name}.wav", 12)
    rows = [(n["onset_s"], n["offset_s"], n["midi"], n["string"]) for n in entry["notes"]]
    return name, {"notes": reference(rows, duration), "duration": duration,
                  "split": "development" if int(entry["player"]) < 3 else "holdout",
                  "dataset": "GuitarSet", "instrument": "acoustic",
                  "bpm": entry["tempo_bpm"], "id": entry["track_id"]}


def egset(folder, client, index):
    name = f"egset-{index:02}"
    base = EGSET + f"{index:02}"
    entry = load_json(folder / f"{name}.jams", client, base + ".jams/content")
    duration = clip(client, base + ".wav/content", folder / f"{name}.wav", 16)
    rows = [(n["time"], n["time"] + n["duration"], n["value"], int(a["annotation_metadata"]["data_source"]))
            for a in entry["annotations"] if a["namespace"] == "note_midi" for n in a["data"]]
    tempo = next((a["data"][0]["value"] for a in entry["annotations"] if a["namespace"] == "tempo"), 120)
    return name, {"notes": reference(rows, duration), "duration": duration, "split": "holdout",
                  "dataset": "EGSet12", "instrument": "electric", "bpm": tempo, "id": f"{index:02}"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=Path(".lab/fingering"))
    parser.add_argument("--dataset", choices=("guitarset", "egset"), required=True)
    parser.add_argument("--remote", action="store_true", help="Send the CC BY clips to the public MuScriptor demo")
    args = parser.parse_args()
    folder = args.folder
    folder.mkdir(parents=True, exist_ok=True)
    provider = MuScriptor(DEFAULT_MUSCRIPTOR)
    cases = GUITARSET_ROWS if args.dataset == "guitarset" else range(1, 13)
    fetch = guitarset if args.dataset == "guitarset" else egset
    with httpx.Client(timeout=40, follow_redirects=True) as client:
        for case in cases:
            try:
                name, result = fetch(folder, client, case)
                path = folder / f"{name}.reference.json"
                path.write_text(json.dumps(result), encoding="utf-8")
                capture = folder / f"{name}.detection.json"
                if args.remote and not capture.exists():
                    start = time.monotonic()
                    prediction = provider.transcribe(folder / f"{name}.wav", "guitar", result["duration"])
                    capture.write_text(json.dumps({"seconds": time.monotonic() - start, "bpm": prediction.bpm,
                                                   "notes": [n.model_dump() for n in prediction.notes]}),
                                       encoding="utf-8")
                print(name, result["id"], result["split"], len(result["notes"]), flush=True)
            except (httpx.HTTPError, ProviderError) as error:
                print(f"{args.dataset} {case}: {error}", flush=True)


if __name__ == "__main__":
    main()
