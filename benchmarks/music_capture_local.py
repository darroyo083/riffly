"""Capture local note detectors on a fixed folder of aligned WAV files."""
import argparse
from io import BytesIO
import json
from pathlib import Path
from time import perf_counter

from backend.riffly.providers import pitch_range


def dettato(weights):
    from dettato import Dettato
    from backend.riffly.tabcnn import add_position_evidence, tabcnn_notes

    model = Dettato.from_pretrained("cuda")

    def detect(path, duration):
        prediction = model.transcribe(str(path))
        notes = [
            {"pitch": int(pitch), "start": float(start), "end": min(duration, float(end))}
            for instrument in prediction.tracks if not instrument.is_drum
            for start, end, pitch, _ in instrument.notes
            if int(pitch) in pitch_range("guitar") and 0 <= start < min(end, duration)
        ]
        tab = tabcnn_notes(path, weights)
        return add_position_evidence(notes, tab), tab

    return detect


def yourmt3():
    import librosa
    import pretty_midi
    from mt3_infer import MT3Session

    session = MT3Session(model="yourmt3", device="cuda")
    session.load()

    def detect(path, duration):
        audio, rate = librosa.load(path, sr=16000, mono=True)
        buffer = BytesIO()
        session.infer(audio, sr=rate).save(file=buffer)
        buffer.seek(0)
        midi = pretty_midi.PrettyMIDI(buffer)
        decoded = [
            {"pitch": n.pitch, "start": n.start, "end": min(duration, n.end), "program": int(track.program)}
            for track in midi.instruments if not track.is_drum
            for n in track.notes if n.pitch in pitch_range("guitar") and 0 <= n.start < min(duration, n.end)
        ]
        path.with_suffix(".yourmt3-all.json").write_text(json.dumps({"notes": decoded}), encoding="utf-8")
        notes = [note for note in decoded if 24 <= note["program"] <= 31]
        return notes, None

    return detect


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("detector", choices=("dettato", "yourmt3"))
    parser.add_argument("folders", type=Path, nargs="+")
    parser.add_argument("--tabcnn", type=Path)
    args = parser.parse_args()
    if args.detector == "dettato" and not args.tabcnn:
        parser.error("--tabcnn is required for the Riffly baseline")
    import soundfile as sf
    import torch

    torch.set_num_threads(2)
    started = perf_counter()
    detect = dettato(args.tabcnn) if args.detector == "dettato" else yourmt3()
    print(json.dumps({"detector": args.detector, "load_seconds": perf_counter() - started}), flush=True)
    for path in sorted(path for folder in args.folders for path in folder.glob("*.wav")):
        output = path.with_suffix(f".{args.detector}.json")
        if output.is_file() and (args.detector != "yourmt3" or path.with_suffix(".yourmt3-all.json").is_file()):
            continue
        torch.cuda.reset_peak_memory_stats()
        started = perf_counter()
        notes, tab = detect(path, sf.info(path).duration)
        report = {"notes": notes, "seconds": perf_counter() - started,
                  "peak_allocated_mib": torch.cuda.max_memory_allocated() / 2**20}
        output.write_text(json.dumps(report), encoding="utf-8")
        if tab is not None:
            path.with_suffix(".tabcnn.json").write_text(json.dumps({"notes": tab}), encoding="utf-8")
        print(path.name, len(notes), round(report["seconds"], 2), round(report["peak_allocated_mib"]), flush=True)


if __name__ == "__main__":
    main()
