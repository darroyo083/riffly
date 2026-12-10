"""Reproduce the external comparison. Only the optional live command uploads audio."""
import argparse
import json
import statistics
import time
from pathlib import Path

from backend.riffly.music import allocate_frets, tuning_for
from backend.riffly.providers import DEFAULT_MUSCRIPTOR, Dettato, MuScriptor, ProviderError, decode_midi
from benchmarks.fixtures import create_fixtures


def metrics(reference, detection, track, *, evaluate_bends=True):
    tuning = tuning_for(track)
    estimated = [
        {"pitch": tuning[note.string - 1] + note.fret, **note.model_dump()}
        for note in allocate_frets(detection.notes, tuning)
    ]
    candidates = sorted(
        (abs(actual["start"] - expected["start"]), i, j)
        for i, expected in enumerate(reference)
        for j, actual in enumerate(estimated)
        if actual["pitch"] == expected["pitch"] and abs(actual["start"] - expected["start"]) <= 0.05
    )
    used_ref, used_est, pairs = set(), set(), []
    for delta, i, j in candidates:
        if i not in used_ref and j not in used_est:
            used_ref.add(i)
            used_est.add(j)
            pairs.append((reference[i], estimated[j], delta))
    count = len(pairs)
    bends = sum(note["bend"] > 0 for note in reference)
    chords = []
    for ref_index, note in enumerate(reference):
        if not chords or note["start"] - reference[chords[-1][0]]["start"] > 0.05:
            chords.append([])
        chords[-1].append(ref_index)
    chords = [chord for chord in chords if len(chord) >= 3]
    return {
        "expected": len(reference), "estimated": len(estimated), "matched": count,
        "precision": round(count / len(estimated), 3) if estimated else 0,
        "recall": round(count / len(reference), 3),
        "f1": round(2 * count / (len(reference) + len(estimated)), 3),
        "string_fret_accuracy_matched": round(sum((a["string"], a["fret"]) == (b["string"], b["fret"])
                                                   for a, b, _ in pairs) / count, 3) if count else None,
        "onset_mae_ms_matched": round(statistics.mean(delta * 1000 for _, _, delta in pairs), 1) if pairs else None,
        "duration_mae_ms_matched": round(statistics.mean(
            abs((a["end"] - a["start"]) - (b["end"] - b["start"])) * 1000 for a, b, _ in pairs
        ), 1) if count else None,
        "chords_all_reference_pitches_found": sum(set(chord) <= used_ref for chord in chords) if chords else None,
        "chords_in_reference": len(chords) if chords else None,
        "correct_bends": sum(a["bend"] > 0 and a["bend"] == b["bend"] for a, b, _ in pairs)
        if bends and evaluate_bends else None,
        "bends_in_reference": bends if evaluate_bends else None,
        "bpm": detection.bpm,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=Path(".lab/fixtures"))
    parser.add_argument("--captured-midi", type=Path)
    parser.add_argument("--live", choices=("muscriptor", "dettato"))
    args = parser.parse_args()
    if not args.live and not args.captured_midi:
        parser.error("Provide --live or --captured-midi")
    manifest_path = args.fixtures / "reference.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else create_fixtures(args.fixtures)
    if args.live:
        provider = MuScriptor(DEFAULT_MUSCRIPTOR) if args.live == "muscriptor" else Dettato(
            "https://kobimusic-dettato-audio-to-midi.hf.space", "Dettato en Hugging Face"
        )
        for name, case in manifest.items():
            started = time.monotonic()
            try:
                detection = provider.transcribe(args.fixtures / f"{name}.wav", case["track"], case["duration"])
                result = metrics(case["notes"], detection, case["track"], evaluate_bends=case.get("evaluate_bends", True))
            except ProviderError as error:
                result = {"error": str(error)}
            print(json.dumps({"provider": args.live, "sample": name, "seconds": round(time.monotonic() - started, 2),
                              **result}, ensure_ascii=True), flush=True)
    if args.captured_midi:
        for path in sorted(args.captured_midi.glob("*.mid")):
            engine, name = path.stem.rsplit("-", 1)
            if name not in manifest:
                continue
            case = manifest[name]
            try:
                detection = decode_midi(path.read_bytes(), case["track"], case["duration"],
                                        labelled=engine.startswith("muscriptor"))
                result = metrics(case["notes"], detection, case["track"], evaluate_bends=case.get("evaluate_bends", True))
            except ProviderError as error:
                result = {"error": str(error)}
            print(json.dumps({"provider": engine, "sample": name, **result}, ensure_ascii=True))


if __name__ == "__main__":
    main()
