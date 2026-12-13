"""Beam search over the ringing notes, last contact and hand position."""

from .fingering import LINKS, candidate_positions, physically_playable
from .harmony import conventional_grip
from .music import FingeringSettings, Note


def phrase_positions(
    notes: list[Note],
    settings: FingeringSettings,
    predictions,
    observed=None,
    *,
    contextual=True,
) -> list[Note]:
    if (
        settings.instrument != "electric"
        or settings.mode not in ("auto", "solo")
        or len(notes) < 8
    ):
        return notes
    t = settings.tuning
    loc = [(n.string, n.fret) for n in notes]
    pitches = [t[s - 1] + f for s, f in loc]
    lock = set()
    pending = set()
    group = 0
    for i, n in enumerate(notes):
        if i == 0 or n.start - notes[group].start > 0.035:
            group = i
        elif i - group >= 3 or conventional_grip(t, tuple(sorted(loc[group : i + 1]))):
            lock.update(range(group, i + 1))
        if not n.fret:
            repeats = sum(
                pitches[j] == pitches[i] and abs(notes[j].start - n.start) < 0.9
                for j in range(max(0, i - 10), min(len(notes), i + 11))
            )
            if not contextual or repeats >= 3:
                lock.add(i)
        if pending or n.techniques or n.bend:
            lock.add(i)
        pending.discard(n.string)
        if LINKS.intersection(n.techniques):
            pending.add(n.string)
    # beam key retains all ringing strings and the position of the hand
    frontier = {((), None, 0): (0.0, None)}
    for k, n in enumerate(notes):
        options = {loc[k]: 0}
        if k not in lock and pitches[k] >= t[0] - 24:
            # A high melody can be played in multiple registers. Only override
            # the spectral target with independent support from both the detector
            # and the hand position on either side of the attack.
            target = predictions[k]
            hint = observed[k] if observed is not None else None
            if (
                contextual
                and not hint
                and n.string == 1
                and 0 < n.fret <= 6
                and observed is not None
            ):
                # Transfer a hand-position hint only when repeated attacks agree.
                peers = [
                    observed[j]
                    for j in range(max(0, k - 16), min(len(notes), k + 17))
                    if pitches[j] == pitches[k]
                    and abs(n.start - notes[j].start) < 1.6
                    and observed[j]
                ]
                if len(peers) >= 2 and all(h == peers[0] for h in peers):
                    hint = peers[0]
            if hint and n.string == 1 and n.fret <= 6 and hint[0] > 1:

                def supports(indices, fret=hint[1], onset=n.start):
                    return any(
                        loc[i][1]
                        and abs(loc[i][1] - fret) <= 3
                        and abs(notes[i].start - onset) < 0.45
                        for i in indices
                    )

                if supports(range(max(0, k - 3), k)) and supports(
                    range(k + 1, min(len(notes), k + 4))
                ):
                    target = hint[1]
            for p in candidate_positions(pitches[k], t):
                s, f = p
                # Do not undo a settled upper-neck line by moving it to low frets on the first string.
                if p != loc[k] and (f > 20 or (s == 1 and 0 < f <= 6)):
                    continue
                gap = min(10, abs(f - target))
                if f == 0 or n.fret == 0:
                    if f == 0:
                        if n.fret and (not contextual or s == 1 or (hint and hint[1])):
                            continue
                        # An open string uses no fretting finger. Its cost cannot be
                        # measured as distance from the predicted hand position.
                        gap = 3.0
                        if hint and not hint[1]:
                            gap -= 1
                    elif hint and hint[1] == f:
                        gap -= 1
                    if p != loc[k]:
                        gap += 1
                options[p] = 0.55 * (p != loc[k]) + gap
        layer = {}
        dt = n.start - notes[k - 1].start if k else 1
        for (ring, last, hand), (cost, path) in frontier.items():
            active = tuple((idx, p) for idx, p in ring if notes[idx].end > n.start)
            held = tuple(p for idx, p in active)
            for p, penalty in options.items():
                if held and not physically_playable(held + (p,), settings.instrument):
                    continue
                s, f = p
                if last and dt <= 0.035 and (p != loc[k] or last != loc[k - 1]):
                    if (s - last[0]) * (pitches[k] - pitches[k - 1]) > 0 or abs(
                        s - last[0]
                    ) > 2:
                        continue
                    if f and last[1] and abs(f - last[1]) > 4:
                        continue
                if last and 0.035 < dt <= 0.18 and (p != loc[k] or last != loc[k - 1]):
                    if f and last[1] and abs(f - last[1]) >= 5:
                        continue
                    if abs(s - last[0]) >= 3:
                        continue
                anchor = hand if dt < 0.5 else 0
                if f:
                    anchor = min(f, max(f - 3, anchor)) if anchor else max(1, f - 1)
                move = 0
                if last and dt < 0.5:
                    ds = abs(last[0] - s)
                    jump = abs(hand - anchor) if hand else 0
                    move = (
                        0.65 * jump
                        + 0.55 * max(0, jump - 2) ** 2
                        + 0.3 * ds
                        + 0.65 * max(0, ds - 1) ** 2
                    ) / (1 + 4 * dt)
                    if f and last[1] and dt <= 0.21:
                        move += 0.5 * abs(f - last[1])
                    if contextual and dt <= 0.21:
                        move += max(0, ds - 1) ** 2
                        if f and last[1]:
                            move += 0.7 * max(0, abs(f - last[1]) - 2)
                    if pitches[k] == pitches[k - 1] and ds:
                        move += 2
                value = cost + penalty + move
                key = active + ((k, p),), p, anchor
                if key not in layer or value < layer[key][0]:
                    layer[key] = (value, (p, path))
        if not layer:
            return notes
        frontier = dict(sorted(layer.items(), key=lambda it: it[1][0])[:12])
    result = notes.copy()
    path = next(iter(frontier.values()))[1]
    for k in reversed(range(len(notes))):
        p, path = path
        if p != loc[k]:
            result[k] = notes[k].model_copy(update={"string": p[0], "fret": p[1]})
    return result
