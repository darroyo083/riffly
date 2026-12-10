"""Compare placement separately from recognition on frozen reference and provider events."""
import argparse
import json
import statistics
import time
import tracemalloc
from collections import defaultdict
from pathlib import Path

from backend.riffly.fingering import ONSET_GROUP, finger_notes, physically_playable
from backend.riffly.music import Detection, FingeringSettings, allocate_frets, tuning_for


def match(reference, played):
    pairs = sorted((abs(ref["start"] - note["start"]), i, j)
                   for i, ref in enumerate(reference) for j, note in enumerate(played)
                   if ref["pitch"] == note["pitch"] and abs(ref["start"] - note["start"]) <= 0.05)
    left, right, result = set(), set(), []
    for _, i, j in pairs:
        if i not in left and j not in right:
            left.add(i)
            right.add(j)
            result.append((i, j))
    return result


def groups(notes):
    result = []
    for index, note in enumerate(notes):
        if not result or note["start"] - notes[result[-1][0]]["start"] > ONSET_GROUP:
            result.append([])
        result[-1].append(index)
    return result


def f1(tp, total):
    return 2 * tp / total if total else 0.0


def run_case(ref, events, algorithm, width, mode, trace_memory):
    tuning = tuning_for("guitar")
    settings = FingeringSettings(mode=mode, instrument=ref["instrument"], tuning=tuning)
    if trace_memory:
        tracemalloc.start()
    wall, cpu = time.perf_counter(), time.process_time()
    if algorithm == "legacy":
        notes = allocate_frets(events, tuning)
    else:
        notes = finger_notes(events, settings, beam_width=width, use_harmony=algorithm != "no-harmony").notes
    wall, cpu = time.perf_counter() - wall, time.process_time() - cpu
    peak = tracemalloc.get_traced_memory()[1] if trace_memory else None
    if trace_memory:
        tracemalloc.stop()
    rendered = [{"pitch": tuning[n.string - 1] + n.fret, **n.model_dump()} for n in notes]
    paired = match(ref["notes"], rendered)
    detection_pairs = match(ref["notes"], [n.model_dump() for n in events])
    correct = {i for i, j in paired if (ref["notes"][i]["string"], ref["notes"][i]["fret"])
               == (rendered[j]["string"], rendered[j]["fret"])}
    matched = {i for i, _ in paired}
    chords = [set(chord) for chord in groups(ref["notes"]) if len(chord) >= 3]
    remaining = set(range(len(events)))
    unchanged = 0
    indices = defaultdict(list)
    for index, event in enumerate(events):
        indices[event.pitch, event.start, event.end].append(index)
    for note in rendered:
        possibilities = indices[note["pitch"], note["start"], note["end"]]
        if possibilities:
            remaining.remove(possibilities.pop())
            unchanged += 1
    previous_anchor = None
    movement, shifts, impossible = 0, 0, 0
    active = []
    for group in groups(rendered):
        for index in group:
            note = rendered[index]
            active = [n for n in active if n["end"] > note["start"] + 1e-8] + [note]
            impossible += not physically_playable(tuple((n["string"], n["fret"]) for n in active), ref["instrument"])
        frets = [rendered[index]["fret"] for index in group if rendered[index]["fret"]]
        if frets:
            anchor = round(statistics.median(frets))
            if previous_anchor is not None:
                delta = abs(anchor - previous_anchor)
                movement += delta
                shifts += delta > 3
            previous_anchor = anchor
    return {
        "reference": len(ref["notes"]), "detected": len(events), "written": len(notes),
        "detection_tp": len(detection_pairs), "written_tp": len(paired), "correct": len(correct),
        "unchanged": unchanged, "movement": movement, "large_shifts": shifts, "impossible": impossible,
        "chords": len(chords), "chord_notes": sum(chord <= matched for chord in chords),
        "chord_frets": sum(chord <= correct for chord in chords),
        "wall": wall, "cpu": cpu, "peak_bytes": peak,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=Path(".lab/fingering"))
    parser.add_argument("--split", choices=("development", "holdout"), required=True)
    parser.add_argument("--source", choices=("reference", "remote"), required=True)
    parser.add_argument("--variants", nargs="+", default=["legacy", "beam1", "beam8", "beam24", "no-harmony"])
    parser.add_argument("--mode", default="auto")
    parser.add_argument("--memory", action="store_true")
    args = parser.parse_args()
    rows = defaultdict(list)
    for path in sorted(args.folder.glob("*.reference.json")):
        ref = json.loads(path.read_text(encoding="utf-8"))
        if ref["split"] != args.split:
            continue
        if args.source == "remote":
            capture = path.with_name(path.name.replace(".reference.", ".detection."))
            if not capture.exists():
                continue
            raw = json.loads(capture.read_text(encoding="utf-8"))["notes"]
        else:
            raw = ref["notes"]
        events = [Detection.model_validate(row) for row in raw]
        for variant in args.variants:
            width = int(variant[4:]) if variant.startswith("beam") else 8
            row = run_case(ref, events, variant, width, args.mode, args.memory)
            rows[(variant, ref["dataset"])].append(row)
            rows[(variant, "total")].append(row)
    for (variant, dataset), results in rows.items():
        units = {key: sum(row[key] for row in results) for key in results[0] if key != "peak_bytes"}
        print(json.dumps({
            "variant": variant, "dataset": dataset, "clips": len(results), **units,
            "note_f1": round(f1(units["detection_tp"], units["reference"] + units["detected"]), 4),
            "tab_pitch_f1": round(f1(units["written_tp"], units["reference"] + units["written"]), 4),
            "tab_f1": round(f1(units["correct"], units["reference"] + units["written"]), 4),
            "matched_fret_accuracy": round(units["correct"] / max(1, units["written_tp"]), 4),
            "peak_bytes": max((row["peak_bytes"] or 0) for row in results) if args.memory else None,
        }), flush=True)


if __name__ == "__main__":
    main()
