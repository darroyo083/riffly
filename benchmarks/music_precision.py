"""Score the same recordings with each local detector and the Riffly arranger."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from backend.riffly.music import Detection, FingeringSettings, tuning_for
from backend.riffly.pipeline import arrange_score
from backend.riffly.tabcnn import add_position_evidence
from benchmarks.fingering_compare import match
from benchmarks.transcription_compare import placed

MODELS = ("dettato", "tabcnn", "basic", "yourmt3", "yourmt3-all", "synthtab", "synthtab-egdb",
          "synthtab-adapted", "consensus", "arbitrated", "routed", "routed-confirmed")


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def reference_subsets(notes):
    chords = []
    rapid = set()
    repeats = set()
    arpeggios = set()
    for i, note in enumerate(notes):
        if not chords or note["start"] - notes[chords[-1][0]]["start"] > 0.025:
            chords.append([])
        chords[-1].append(i)
        for j in range(i - 1, -1, -1):
            previous = notes[j]
            gap = note["start"] - previous["start"]
            if gap > 0.25:
                break
            if 0.025 < gap <= 0.12:
                rapid.add(i)
            if 0.025 < gap <= 0.22 and previous["pitch"] == note["pitch"]:
                repeats.add(i)
            if 0.025 < gap and previous["end"] > note["start"] and previous["string"] != note["string"]:
                arpeggios.add(i)
    return rapid, repeats, arpeggios, [set(c) for c in chords if len({notes[i]["pitch"] for i in c}) >= 3]


def arrange_case(reference, raw, tab):
    tuning = tuning_for("guitar")
    settings = FingeringSettings(instrument=reference["instrument"], tuning=tuning)
    raw_with_hints = [{key: value for key, value in note.items() if key != "position_hint"} for note in raw]
    if tab:
        add_position_evidence(raw_with_hints, tab)
    events = [Detection.model_validate(row) for row in raw_with_hints]
    return arrange_score(events, round(reference["bpm"] or 120), settings)


def score_case(reference, raw, tab):
    expected = reference["notes"]
    tuning = tuning_for("guitar")
    arranged = arrange_case(reference, raw, tab)
    actual = placed(arranged.notes, tuning)
    pairs = match(expected, actual)
    found = {i for i, _ in pairs}
    correct = sum((expected[i]["string"], expected[i]["fret"]) == (actual[j]["string"], actual[j]["fret"])
                  for i, j in pairs)
    durations = sum(abs(expected[i]["end"] - actual[j]["end"]) <=
                    max(0.05, 0.2 * (expected[i]["end"] - expected[i]["start"])) for i, j in pairs)
    rapid, repeats, arpeggios, chords = reference_subsets(expected)
    return {
        "reference": len(expected), "raw": len(raw), "raw_hits": len(match(expected, raw)), "written": len(actual),
        "hits": len(pairs), "positions": correct, "ends": durations,
        "rapid": len(rapid), "rapid_hits": len(rapid & found), "repeat": len(repeats),
        "repeat_hits": len(repeats & found), "arpeggio": len(arpeggios), "arpeggio_hits": len(arpeggios & found),
        "chords": len(chords), "chord_hits": sum(group <= found for group in chords),
    }


def summarize(results):
    row = {key: sum(result[key] for result in results) for key in results[0]}
    return row | {
        "clips": len(results),
        "note_f1": 2 * row["hits"] / max(1, row["reference"] + row["written"]),
        "raw_f1": 2 * row["raw_hits"] / max(1, row["reference"] + row["raw"]),
        "tab_f1": 2 * row["positions"] / max(1, row["reference"] + row["written"]),
        "offset_f1": 2 * row["ends"] / max(1, row["reference"] + row["written"]),
        "false_positives": row["written"] - row["hits"],
    }


def evaluate(folder, isolation=False):
    summaries = defaultdict(list)
    cases = {}
    variants = [(label, label, None) for label in MODELS]
    if isolation:
        variants = [
            (condition if model == "dettato" else f"{model}-{condition}", model, condition)
            for model in ("dettato", "yourmt3") for condition in ("dry", "mix", "bs", "mel")
        ]
    for ref in sorted(folder.glob("*.reference.json")):
        reference = load(ref)
        name = ref.name.removesuffix(".reference.json")
        for label, model, condition in variants:
            stem = f"{name}-{condition}" if condition else name
            predicted = folder / f"{stem}.{model}.json"
            if not predicted.is_file():
                continue
            raw = load(predicted)["notes"]
            evidence = folder / f"{stem}.tabcnn.json"
            tab = raw if raw and "string" in raw[0] else load(evidence)["notes"] if evidence.is_file() else []
            score = score_case(reference, raw, tab)
            summaries[(reference["dataset"], label)].append(score)
            summaries[("total", label)].append(score)
            cases[f"{name}/{label}"] = score
    return {"aggregate": {f"{dataset}/{label}": summarize(rows)
                          for (dataset, label), rows in sorted(summaries.items())}, "cases": cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--isolation", action="store_true")
    args = parser.parse_args()
    report = evaluate(args.folder, args.isolation)
    (args.folder / "metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    for key, row in report["aggregate"].items():
        if key.startswith("total/"):
            print(key, f"n={row['reference']}", f"raw={row['raw_f1']:.4f}",
                  f"notes={row['note_f1']:.4f}", f"tabs={row['tab_f1']:.4f}",
                  f"repeats={row['repeat_hits']}/{row['repeat']}", f"chords={row['chord_hits']}/{row['chords']}")


if __name__ == "__main__":
    main()
