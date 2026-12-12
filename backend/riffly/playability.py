"""Review fixed attacks in rapid phrases, without quantizing or dropping notes."""

from itertools import product

from .fingering import LINKS, candidate_positions, physically_playable
from .register import lead_positions
from .music import FingeringSettings, Note


def gap(a, b):
    return b[0].start - a[0].start


def pressure(shape):
    frets = [f for s, f in shape if f]
    if len(shape) < 2:
        return 0.0
    skipped = abs(shape[0][0] - shape[1][0]) - 1
    spread = max(frets) - min(frets) if frets else 0
    return 1.8 * max(0, skipped) ** 2 + 1.2 * max(0, spread - 3) ** 2


def movement(a, b, dt):
    if dt > 0.21:
        return 0.0

    def distance(x, y):
        jump = abs(x[1] - y[1]) if x[1] and y[1] else 0
        cross = abs(x[0] - y[0])
        return (
            0.12 * jump
            + 0.24 * cross
            + 0.8 * max(0, jump - 3) ** 2
            + 0.75 * max(0, cross - 1) ** 2
        )

    if len(a) == len(b):
        cost = sum(distance(x, y) for x, y in zip(a, b))
    else:
        cost = min(distance(x, y) for x in a for y in b)
    return cost * min(1.6, 0.12 / dt)


def review_positions(notes: list[Note], settings: FingeringSettings) -> list[Note]:
    return lead_positions(review_motion(notes, settings), settings)


def review_motion(notes: list[Note], settings: FingeringSettings) -> list[Note]:
    """Keep the original fingering as a candidate at every step of the search."""
    if settings.instrument == "bass" or settings.mode not in ("auto", "solo"):
        return notes
    tuning = settings.tuning

    def pitch(n):
        return tuning[n.string - 1] + n.fret

    groups = []
    for n in notes:
        if not groups or n.start - groups[-1][0].start > 0.035:
            groups.append([])
        groups[-1].append(n)
    # A linked note must still reach its original target on the same string.
    locked = set()
    pending = set()
    for k, h in enumerate(groups):
        if pending:
            locked.add(k)
        for n in h:
            pending.discard(n.string)
            if LINKS.intersection(n.techniques):
                pending.add(n.string)
                locked.add(k)
    out = []
    i = 0
    held = 0.0
    while i < len(groups):
        g = groups[i]
        last = max(n.end for n in g)
        if (
            i in locked
            or held > g[0].start
            or len(g) > 2
            or any(n.bend or n.techniques for n in g)
        ):
            held = max(held, last)
            out.extend(g)
            i += 1
            continue
        j = i + 1
        while j < len(groups):
            h = groups[j]
            if (
                j in locked
                or gap(groups[j - 1], h) > 0.21
                or len(h) > 2
                or any(n.bend or n.techniques for n in h)
            ):
                break
            if j > i + 1 and max(n.end for n in groups[j - 2]) > h[0].start:
                break
            j += 1
        # Leave ringing tails at a phrase boundary in their original positions.
        while (
            j > i
            and j < len(groups)
            and max(n.end for n in groups[j - 1]) > groups[j][0].start
        ):
            j -= 1
        if j - i < 4:
            out.extend(g)
            held = last
            i += 1
            continue
        run = [sorted(h, key=pitch) for h in groups[i:j]]
        original = [tuple((n.string, n.fret) for n in h) for h in run]
        times = [h[0].start for h in groups[i:j]]
        risk = any(pressure(shape) > 3 for shape in original) or any(
            movement(a, b, times[k + 1] - times[k]) > 3
            for k, (a, b) in enumerate(zip(original, original[1:]))
        )
        if not risk:
            out.extend(n for h in run for n in h)
            i = j
            continue
        # Dynamic programming over simultaneous shapes, in voice order.
        # Only the preceding group can still ring within a run.
        layers = []
        for k, h in enumerate(run):
            layer = {}
            choices = [
                candidate_positions(pitch(n), tuning) if n.fret else ((n.string, 0),)
                for n in h
            ]
            for shape in product(*choices):
                if (
                    len(shape) == 2
                    and shape != original[k]
                    and abs(shape[0][1] - shape[1][1]) > 3
                    and all(f for s, f in shape)
                ):
                    continue
                if not physically_playable(shape, settings.instrument):
                    continue
                if (k == 0 or k == len(run) - 1) and shape != original[k]:
                    continue
                if len(h) == 2 and shape[0][0] < shape[1][0] and shape != original[k]:
                    continue
                cost = pressure(shape) + sum(
                    1.6 if y[1] else 3.2 for x, y in zip(original[k], shape) if x != y
                )
                if not k:
                    layer[shape] = cost, None
                    continue
                best = (float("inf"), None)
                for prior, (acc, _) in layers[-1].items():
                    if len(prior) == len(shape) == 2 and (
                        shape != original[k] or prior != original[k - 1]
                    ):
                        if (
                            all(f for s, f in prior + shape)
                            and abs(sum(f for s, f in prior) - sum(f for s, f in shape))
                            >= 8
                        ):
                            continue
                    ringing = tuple(
                        x for x, n in zip(prior, run[k - 1]) if n.end > times[k]
                    )
                    if (
                        ringing
                        and not (prior == original[k - 1] and shape == original[k])
                        and not physically_playable(
                            ringing + shape, settings.instrument
                        )
                    ):
                        continue
                    total = acc + cost + movement(prior, shape, times[k] - times[k - 1])
                    if total < best[0]:
                        best = total, prior
                if best[1]:
                    layer[shape] = best
            layers.append(layer)
        if layers[-1]:
            chosen = min(layers[-1], key=lambda s: layers[-1][s][0])
            for k in reversed(range(len(run))):
                original[k] = chosen
                chosen = layers[k][chosen][1]
        out.extend(
            n.model_copy(update=dict(string=s, fret=f))
            for h, shape in zip(run, original)
            for n, (s, f) in zip(h, shape)
        )
        i = j
    return sorted(out, key=lambda n: (n.start, n.string))
