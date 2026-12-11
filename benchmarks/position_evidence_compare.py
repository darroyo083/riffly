"""Compare placement weights on frozen detections and per-string reference notes."""
import argparse
from collections import defaultdict
from pathlib import Path
from statistics import median
from time import perf_counter

from backend.riffly.fingering import POSITION_EVIDENCE_WEIGHT, finger_notes
from backend.riffly.music import FingeringSettings, tuning_for
from benchmarks.transcription_compare import comparison, events, load, metrics, placed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    results = defaultdict(list)
    durations = defaultdict(list)

    for path in sorted(args.folder.glob("*.reference.json")):
        ref = load(path)
        name = path.name.removesuffix(".reference.json")
        notes = events(load(path.with_name(f"{name}.prediction.json"))["notes"])
        tuning = tuning_for("guitar")
        settings = FingeringSettings(instrument=ref["instrument"], tuning=tuning)
        onset_group = min(0.018, 60 / round(ref["bpm"] or 120) / 20)
        for label, weight in (("previous", 1.5), ("candidate", POSITION_EVIDENCE_WEIGHT)):
            started = perf_counter()
            score = finger_notes(notes, settings, onset_group=onset_group, evidence_weight=weight)
            elapsed = perf_counter() - started
            row = comparison(ref["notes"], placed(score.notes, tuning))
            for dataset in (ref["dataset"], "total"):
                results[dataset, label].append(row)
                durations[dataset, label].append(elapsed)

    for (dataset, label), rows in sorted(results.items()):
        summary = metrics(rows)
        position_accuracy = summary["string_fret_accuracy"] or 0
        tab_f1 = summary["f1"] * position_accuracy
        print(
            dataset, label, f"clips={summary['clips']}", f"reference={summary['reference']}",
            f"note_F1={summary['f1']:.4f}", f"tab_F1={tab_f1:.4f}",
            f"position_accuracy={position_accuracy:.4f}",
            f"offset_F1={summary['offset_f1']:.4f}",
            f"false_positives={summary['detected'] - summary['matches']}", f"missed={summary['lost']}",
            f"median_ms={median(durations[dataset, label]) * 1000:.2f}",
        )


if __name__ == "__main__":
    main()
