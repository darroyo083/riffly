"""Compare the two practice passes using existing annotations or saved detector files."""

import argparse
import json
from collections import Counter
from pathlib import Path

from backend.riffly.fingering import finger_notes, physically_playable
from backend.riffly.music import Detection, FingeringSettings, tuning_for
from backend.riffly.playability import review_motion
from backend.riffly.register import lead_positions
from benchmarks.fingering_compare import match


def evaluate(path, detector):
    data = json.loads(path.read_bytes())
    ref = data["notes"]
    tuning = tuning_for("guitar")
    assert all(tuning[n["string"] - 1] + n["fret"] == n["pitch"] for n in ref)
    settings = FingeringSettings(tuning=tuning, instrument=data["instrument"])
    source = path.with_name(path.name.replace(".reference.", f".{detector}."))
    events = [
        Detection.model_validate(n) for n in json.loads(source.read_bytes())["notes"]
    ]
    arrangement = finger_notes(
        events, settings, onset_group=min(0.018, 3 / (data["bpm"] or 100))
    )
    before = review_motion(arrangement.notes, settings)
    after = lead_positions(before, settings)
    played, active = [], []
    for a, b in zip(before, after, strict=True):
        pitch = tuning[a.string - 1] + a.fret
        assert pitch == tuning[b.string - 1] + b.fret
        assert a.model_copy(update={"string": b.string, "fret": b.fret}) == b
        active = [n for n in active if n.end > b.start] + [b]
        assert physically_playable(
            tuple((n.string, n.fret) for n in active), settings.instrument
        )
        played.append(dict(start=b.start, pitch=pitch))
    pairs = match(ref, played)
    counts = Counter(
        matched=len(pairs),
        predicted=len(before),
        reference=len(ref),
        moved=sum(a != b for a, b in zip(before, after)),
    )
    for i, j in pairs:
        high = 0 <= ref[i]["pitch"] - tuning[0] <= 6
        counts["high"] += high
        for label, notes in [("before", before), ("after", after)]:
            hit = ref[i]["string"] == notes[j].string
            counts[label] += hit
            counts["high_" + label] += high and hit
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--detector", default="reference")
    args = parser.parse_args()
    total = Counter()
    for path in args.files:
        result = evaluate(path, args.detector)
        print(path.name, result["moved"], result["after"] - result["before"])
        total.update(result)
    print(total)
