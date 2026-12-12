"""Register-aware revoicing of electric lead lines with fixed attacks."""

from .fingering import LINKS, candidate_positions, physically_playable
from .music import FingeringSettings, Note


def lead_positions(
    notes: list[Note],
    settings: FingeringSettings,
    protected: frozenset[tuple[float, int]] = frozenset(),
) -> list[Note]:
    """Preserve pitch, timing and playing technique. Input is in onset order."""
    if settings.instrument != "electric" or settings.mode not in ("auto", "solo"):
        return notes
    tuning = settings.tuning
    result = notes.copy()
    pitches = [tuning[n.string - 1] + n.fret for n in notes]
    original = [(n.string, n.fret) for n in notes]
    pending = set()
    locked = set()
    active = []
    for i, n in enumerate(notes):
        active = [k for k in active if notes[k].end > n.start]
        if pending or n.techniques or n.bend or (n.start, pitches[i]) in protected:
            locked.add(i)
        pending.discard(n.string)
        if LINKS.intersection(n.techniques):
            pending.add(n.string)
        if i and n.start - notes[i - 1].start <= 0.035:
            locked.update((i - 1, i))
        if active and (
            len(active) > 1 or active[0] != i - 1 or notes[i - 1].end - n.start > 0.08
        ):
            locked.update(active)
            locked.add(i)
        # Low open drones need no fretting finger. Alternatives never use strings 5/6.
        if n.fret or n.string < 5:
            active.append(i)
        else:
            locked.add(i)

    def cost(a, b, dt):
        jump = abs(a[1] - b[1]) if a[1] and b[1] else 0
        cross = abs(a[0] - b[0])
        return (
            0.13 * jump
            + 0.45 * cross
            + 0.8 * max(0, jump - 3) ** 2
            + 0.75 * max(0, cross - 1) ** 2
        ) / (1 + 3 * dt)

    i = 0
    while i < len(notes):
        if i in locked:
            i += 1
            continue
        j = i + 1
        while (
            j < len(notes)
            and j not in locked
            and notes[j].start - notes[j - 1].end <= 0.32
        ):
            j += 1
        line = pitches[i:j]
        # Never move notes across a ringing chord or a linked articulation.
        if (
            len(line) < 5
            or sum(v >= tuning[0] for v in line) < 3
            or (i and notes[i - 1].end > notes[i].start)
            or (j < len(notes) and notes[j - 1].end > notes[j].start)
        ):
            i = j
            continue
        if sum(s == 1 and f <= 6 for s, f in original[i:j]) < 2:
            i = j
            continue
        layers = []
        for k in range(i, j):
            # Nearby pitches predict the hand region. A repeated open pedal is an anchor.
            left, right = max(i, k - 8), min(j, k + 9)
            window = sorted(pitches[left:right])
            # Do not put a new fretted attack on a recurring open drone.
            pedals = {
                s
                for s, f in original[left:right]
                if not f and original[left:right].count((s, 0)) >= 3
            }
            center = window[len(window) // 2]
            target = min(15, max(10, center - tuning[1] + 2))
            old = original[k]
            choices = [old]
            if (
                not pedals
                and old[0] <= 4
                and pitches[k] >= tuning[2]
                and center >= tuning[0] - 4
                and window[len(window) // 4] >= tuning[2]
                and (old[1] or window.count(pitches[k]) < 3)
            ):
                choices += [
                    p
                    for p in candidate_positions(pitches[k], tuning)
                    if p != old and 3 <= p[1] <= 19 and p[0] <= 4
                ]
            layer = {}
            for pos in choices:
                fret = pos[1]
                penalty = 0.32 * min(8, max(0, abs(fret - target) - 1.5)) + 0.7 * (
                    pos != old
                )
                if k == i:
                    if i and notes[i].start - notes[i - 1].start < 0.4:
                        penalty += cost(
                            original[i - 1], pos, notes[i].start - notes[i - 1].start
                        )
                    layer[pos] = (penalty, None)
                    continue
                if (
                    k == j - 1
                    and j < len(notes)
                    and notes[j].start - notes[k].start < 0.4
                ):
                    penalty += cost(pos, original[j], notes[j].start - notes[k].start)
                for prev, (total, _) in layers[-1].items():
                    if notes[k - 1].end > notes[k].start and not physically_playable(
                        (prev, pos), settings.instrument
                    ):
                        continue
                    value = (
                        total
                        + penalty
                        + cost(prev, pos, notes[k].start - notes[k - 1].start)
                    )
                    if pos not in layer or value < layer[pos][0]:
                        layer[pos] = (value, prev)
            layers.append(layer)
        if layers[-1]:
            pos = min(layers[-1], key=lambda x: layers[-1][x][0])
            for k in reversed(range(i, j)):
                if pos != original[k]:
                    result[k] = notes[k].model_copy(
                        update=dict(string=pos[0], fret=pos[1])
                    )
                pos = layers[k - i][pos][1]
        i = j
    return result
