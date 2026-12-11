"""Compare detectors, acoustic onset refinement and actual fret assignment."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import median

from backend.riffly.fingering import finger_notes
from backend.riffly.music import Detection, FingeringSettings, Score, tuning_for
from backend.riffly.pipeline import arrange_score
from backend.riffly.tabcnn import add_position_evidence
from benchmarks.fingering_compare import match
from benchmarks.spectral_attacks import refine_attacks


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def events(raw):
    return [Detection.model_validate(row) for row in raw]


def comparison(reference, candidate):
    pairs = match(reference, candidate)
    exact = sum((reference[i]["string"], reference[i]["fret"]) == (candidate[j]["string"], candidate[j]["fret"])
                for i, j in pairs) if reference and candidate and "string" in reference[0] and "string" in candidate[0] else None
    starts = [abs(reference[i]["start"] - candidate[j]["start"]) for i, j in pairs]
    ends = [abs(reference[i]["end"] - candidate[j]["end"]) for i, j in pairs]
    correct_end = sum(error <= max(0.05, 0.2 * (reference[i]["end"] - reference[i]["start"]))
                      for (i, _), error in zip(pairs, ends))
    return len(reference), len(candidate), len(pairs), correct_end, exact, starts, ends


def metrics(runs):
    support, guessed, true, offsets = [sum(run[i] for run in runs) for i in range(4)]
    exact = sum(run[4] for run in runs if run[4] is not None)
    return {"clips": len(runs), "reference": support, "detected": guessed, "matches": true,
            "lost": support - true, "precision": true / max(1, guessed), "recall": true / max(1, support),
            "f1": 2 * true / max(1, support + guessed), "offset_f1": 2 * offsets / max(1, support + guessed),
            "onset_median_ms": 1000 * median([v for run in runs for v in run[5]] or [0]),
            "offset_median_ms": 1000 * median([v for run in runs for v in run[6]] or [0]),
            "string_fret_accuracy": exact / max(1, true) if any(run[4] is not None for run in runs) else None}


def ensemble(primary, basic, dettato):
    # Evaluate adding only pitches supported independently by two secondary models.
    combined = list(primary)
    for i, j in match(basic, dettato):
        left, right = basic[i], dettato[j]
        start = (left["start"] + right["start"]) / 2
        if any(note["pitch"] == left["pitch"] and abs(note["start"] - start) < 0.075 for note in combined):
            continue
        if left.get("confidence", 1) >= 0.4:
            combined.append(left)
    return combined


def placed(notes, tuning):
    return [note.model_dump() | {"pitch": tuning[note.string - 1] + note.fret} for note in notes]


def stages(raw, source, settings, bpm):
    detections = events(raw)
    old = finger_notes(detections, settings, onset_group=0.045, release_tolerance=0)
    new = arrange_score(detections, bpm, settings)
    refined = refine_attacks(source, detections)
    return {"provider": raw, "spectral": [note.model_dump() for note in refined],
            "fingering-before": placed(old.notes, settings.tuning),
            "fingering-after": placed(new.notes, settings.tuning)}, old, new


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(".lab/fingering"))
    parser.add_argument("--captured", type=Path, default=Path(".lab/transcription"))
    parser.add_argument("--dettato", type=Path, default=Path(".lab/isolation/dettato-results"))
    parser.add_argument("--renacer", type=Path, default=Path(".lab/isolation/listen/Renacer-BS-RoFormer.wav"))
    parser.add_argument("--export-case", action="append", default=[])
    args = parser.parse_args()
    scores = defaultdict(list)
    results = {}
    for path in sorted(args.source.glob("*.reference.json")):
        name = path.name.removesuffix(".reference.json")
        reference = load(path)
        target = reference["notes"]
        source = path.with_name(name + ".wav")
        settings = FingeringSettings(instrument=reference["instrument"], tuning=tuning_for("guitar"))
        detections = args.source / f"{name}.detection.json"
        if not detections.is_file():
            detections = args.captured / f"{name}.muscriptor.json"
        basic_path = args.captured / f"{name}.basic.json"
        dettato_path = args.dettato / f"{name}.dettato-cuda.json"
        tabcnn_path = args.captured / f"{name}.tabcnn.json"
        candidates = {}
        if detections.is_file():
            provider = load(detections)
            bpm = round(reference["bpm"] or 120)
            candidates, old, new = stages(provider["notes"], source, settings, bpm)
            if name in args.export_case:
                baseline = Score(bpm=bpm, notes=old.notes, fingering=settings)
                (args.captured / f"{name}-antes.json").write_text(baseline.model_dump_json(), encoding="utf-8")
                (args.captured / f"{name}-despues.json").write_text(new.model_dump_json(), encoding="utf-8")
        if basic_path.is_file():
            candidates["basic"] = load(basic_path)["notes"]
        if tabcnn_path.is_file():
            candidates["tabcnn"] = load(tabcnn_path)["notes"]
        if dettato_path.is_file():
            data = load(dettato_path)["notes"]
            candidates["dettato"] = data
            applied = arrange_score(events(data), round(reference["bpm"] or 120), settings)
            candidates["dettato-arranged"] = placed(applied.notes, settings.tuning)
            if name in args.export_case:
                (args.captured / f"{name}-dettato.json").write_text(applied.model_dump_json(), encoding="utf-8")
            if "tabcnn" in candidates:
                guided = events(add_position_evidence([dict(note) for note in data], candidates["tabcnn"]))
                for weight in (1.5, 4):
                    alternative = finger_notes(guided, settings, evidence_weight=weight)
                    candidates[f"dettato-tabcnn-{weight}"] = placed(alternative.notes, settings.tuning)
                if name in args.export_case:
                    score = arrange_score(guided, round(reference["bpm"] or 120), settings)
                    (args.captured / f"{name}-actual.json").write_text(score.model_dump_json(), encoding="utf-8")
        if {"provider", "basic", "dettato"} <= candidates.keys():
            candidates["ensemble"] = ensemble(candidates["provider"], candidates["basic"], candidates["dettato"])
            candidates["dettato-ensemble"] = ensemble(candidates["dettato"], candidates["basic"], candidates["provider"])
            for kind in ("provider", "basic", "dettato"):
                candidates[f"{kind}-comparables"] = candidates[kind]
        tests = {key: comparison(target, notes) for key, notes in candidates.items()}
        results[name] = {key: metrics([value]) for key, value in tests.items()}
        for key, value in tests.items():
            scores[reference["split"], reference["dataset"], key].append(value)
    capture = args.captured / "Renacer-muscriptor.json"
    if capture.is_file():
        import soundfile as sf

        raw = load(capture)
        settings = FingeringSettings(instrument="electric", tuning=tuning_for("guitar"))
        candidates, old, new = stages(raw["notes"], args.renacer, settings, raw["bpm"] or 120)
        (args.captured / "Renacer-despues-guitar.json").write_text(new.model_dump_json(), encoding="utf-8")
        print("Renacer", sf.info(args.renacer).duration, len(raw["notes"]), len(old.notes), len(new.notes), flush=True)
        candidate = args.dettato / f"{args.renacer.stem}.dettato-cuda.json"
        if candidate.is_file():
            data = load(candidate)["notes"]
            score = arrange_score(events(data), raw["bpm"] or 120, settings)
            (args.captured / "Renacer-dettato-guitar.json").write_text(score.model_dump_json(), encoding="utf-8")
            print("Renacer Dettato", len(data), len(score.notes), flush=True)
    aggregate = {" / ".join(key): metrics(value) for key, value in scores.items()}
    (args.captured / "transcription-metrics.json").write_text(json.dumps({"aggregate": aggregate, "clips": results}, indent=2), encoding="utf-8")
    for label, result in aggregate.items():
        print(label, round(result["f1"], 4), result["clips"], result["matches"], result["lost"], flush=True)


if __name__ == "__main__":
    main()
