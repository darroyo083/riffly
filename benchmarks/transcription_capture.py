"""Capture comparable note detections for annotated or private recordings."""

import argparse
import json
from pathlib import Path
import time


def providers(name, tabcnn_path):
    if name == "basic":
        from basic_pitch import FilenameSuffix, build_icassp_2022_model_path
        from basic_pitch.inference import Model, predict

        model = Model(build_icassp_2022_model_path(FilenameSuffix.onnx))

        def pitch(audio, duration):
            _, _, events = predict(audio, model, minimum_note_length=45)
            return None, [{"pitch": int(pitch), "start": float(start), "end": float(min(end, duration)), "confidence": float(amp)}
                          for start, end, pitch, amp, _ in events if 40 <= pitch <= 88 and 0 <= start < min(end, duration)]

        return pitch

    if name == "dettato-cuda":
        from dettato import Dettato

        model = Dettato.from_pretrained("cuda")

        def dettato(audio, duration):
            result = model.transcribe(str(audio))
            notes = [{"pitch": int(pitch), "start": float(start), "end": float(min(end, duration))}
                     for track in result.tracks if not track.is_drum
                     for start, end, pitch, _ in track.notes if 40 <= pitch <= 88 and 0 <= start < min(end, duration)]
            return None, notes

        return dettato

    if name == "tabcnn":
        from backend.riffly.tabcnn import tabcnn_notes

        def tabcnn(audio, _duration):
            return None, tabcnn_notes(audio, tabcnn_path)

        return tabcnn

    from backend.riffly.providers import DEFAULT_MUSCRIPTOR, Dettato, MuScriptor

    selected = (MuScriptor(DEFAULT_MUSCRIPTOR) if name == "muscriptor" else
                Dettato("https://kobimusic-dettato-audio-to-midi.hf.space", "Dettato"))

    def remote(audio, duration):
        result = selected.transcribe(audio, "guitar", duration)
        return result.bpm, [note.model_dump() for note in result.notes]

    return remote


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=("basic", "muscriptor", "dettato", "dettato-cuda", "tabcnn"))
    parser.add_argument("--source", type=Path, default=Path(".lab/fingering"))
    parser.add_argument("--output", type=Path, default=Path(".lab/transcription"))
    parser.add_argument("--audio", type=Path, nargs="*")
    parser.add_argument("--tabcnn", type=Path, default=Path(".lab/transcription/tabcnn-gpfx.onnx"))
    args = parser.parse_args()
    import soundfile as sf

    args.output.mkdir(parents=True, exist_ok=True)
    transcribe = providers(args.provider, args.tabcnn)
    inputs = args.audio or [path.with_name(path.name.removesuffix(".reference.json") + ".wav")
                           for path in sorted(args.source.glob("*.reference.json"))]
    for audio in inputs:
        destination = args.output / f"{audio.stem}.{args.provider}.json"
        if destination.exists():
            continue
        begin = time.perf_counter()
        bpm, notes = transcribe(audio, sf.info(audio).duration)
        result = {"bpm": bpm, "notes": notes, "seconds": time.perf_counter() - begin}
        destination.write_text(json.dumps(result), encoding="utf-8")
        print(audio.name, len(notes), round(result["seconds"], 2), flush=True)


if __name__ == "__main__":
    main()
