from functools import lru_cache

from .music import Detection

SCALES = (
    (0, 2, 4, 5, 7, 9, 11),  # major
    (0, 2, 3, 5, 7, 8, 10),  # natural minor
    (0, 2, 4, 7, 9), (0, 3, 5, 7, 10), (0, 3, 5, 6, 7, 10),  # pentatonics, blues
)
MAJOR_SHAPES = (
    (-1, 3, 2, 0, 1, 0),   # C, templates are bass-first
    (-1, 0, 2, 2, 2, 0),   # A
    (3, 2, 0, 0, 0, 3),    # G
    (0, 2, 2, 1, 0, 0),    # E
    (-1, -1, 0, 2, 3, 2),  # D
)
OTHER_SHAPES = (
    (0, 2, 2, 0, 0, 0), (-1, 0, 2, 2, 1, 0), (-1, -1, 0, 2, 3, 1),
    (0, 2, 0, 1, 0, 0), (-1, 0, 2, 0, 2, 0), (-1, -1, 0, 2, 1, 2),
    (-1, 3, 2, 0, 0, 0), (-1, 0, 2, 1, 2, 0),
)


def infer_scale(events: list[Detection]) -> frozenset[int]:
    if not events:
        return frozenset()
    chroma = [0.0] * 12
    for event in events:
        chroma[event.pitch % 12] += 0.1 + min(event.end - event.start, 0.6)
    if sum(value > 0 for value in chroma) < 4:
        return frozenset()
    total = sum(chroma)
    previous = events[-1].pitch % 12
    choices = []
    for root in range(12):
        for intervals in SCALES:
            tones = frozenset((root + interval) % 12 for interval in intervals)
            coverage = sum(chroma[tone] for tone in tones) / total
            score = coverage - len(tones) * 0.028 + 0.12 * chroma[root] / total + (0.03 if root == previous else 0)
            choices.append((score, tones))
    best = max(choices, key=lambda x: x[0])
    return best[1] if best[0] > 0.58 else frozenset()


@lru_cache(maxsize=256)
def scale_window(tuning: tuple[int, ...], scale: frozenset[int], position: int) -> float:
    if not scale:
        return 0
    # Prefer windows with a usable run on several strings. Every pitch is still legal.
    runs = [sum((pitch + fret) % 12 in scale for fret in range(position, position + 5)) for pitch in tuning]
    return sum(min(3, count) for count in runs) / (3 * len(tuning))


@lru_cache(maxsize=2048)
def conventional_grip(tuning: tuple[int, ...], notes: tuple[tuple[int, int], ...]) -> bool:
    if len(tuning) != 6:
        return False
    intervals = tuple(high - low for high, low in zip(tuning, tuning[1:]))
    if intervals == (5, 4, 5, 5, 7):
        # Drop tunings put the root, fifth and octave on adjacent bass
        # strings at the same fret. Prefer that physical grip over a needlessly
        # wide inversion, without adding or changing any detected pitch.
        if (tuple(sorted(string for string, _ in notes)) in ((5, 6), (4, 5, 6))
                and len({fret for _, fret in notes}) == 1):
            return True
        # The upper five strings retain the same intervals as standard tuning.
        if len(notes) >= 3 and all(string != 6 for string, _ in notes):
            return conventional_grip(tuning[:-1] + (tuning[-1] + 2,), notes)
        return False
    if len(notes) < 3 or intervals != (5, 4, 5, 5, 5):
        return False
    # Compare partial or full voicings against transposable CAGED and common open/seventh grips.
    for shape in MAJOR_SHAPES + OTHER_SHAPES:
        first_string, first_fret = notes[0]
        base = shape[6 - first_string]
        shift = first_fret - base
        if base >= 0 and shift >= 0 and all(
            shape[6 - string] >= 0 and shape[6 - string] + shift == fret for string, fret in notes
        ):
            return True
    return False
