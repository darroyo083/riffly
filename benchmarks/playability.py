"""Audit a saved score without modifying it. Use python -m benchmarks.playability score.json."""

from collections import Counter
import sys
from pathlib import Path
from backend.riffly.playability import review_positions
from backend.riffly.fingering import physically_playable
from backend.riffly.music import Score


def metrics(notes, instrument):
    counts = Counter(notes=len(notes))
    groups = []
    active = []
    for note in notes:
        active = [p for p in active if p.end > note.start] + [note]
        counts["conflicts"] += not physically_playable(tuple((n.string, n.fret) for n in active), instrument)
        if not groups or note.start - groups[-1][0].start > 0.035:
            groups.append([])
        groups[-1].append(note)
    counts["wide_dyads"] = sum(len(g) == 2 and abs(g[0].string - g[1].string) >= 3 for g in groups)
    for a, b in zip(groups, groups[1:]):
        if b[0].start - a[0].start > 0.18 or len(a) != 1 or len(b) != 1:
            continue
        x, y = a[0], b[0]
        counts["string_skips"] += abs(x.string - y.string) >= 3
        if x.fret and y.fret:
            counts["travel"] += abs(x.fret - y.fret)
            counts["jumps"] += abs(x.fret - y.fret) >= 5
    return dict(counts)


def audit(score):
    settings = score.fingering
    original = score.notes
    reviewed = review_positions(original, settings)

    def events(notes):
        return Counter(
            (n.start, n.end, settings.tuning[n.string - 1] + n.fret, n.bend, n.techniques) for n in notes
        )

    assert events(original) == events(reviewed)
    print(metrics(original, settings.instrument), metrics(reviewed, settings.instrument))


if __name__ == "__main__":
    for file in sys.argv[1:]:
        audit(Score.model_validate_json(Path(file).read_bytes()))
