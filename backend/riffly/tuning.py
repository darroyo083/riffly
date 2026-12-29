"""Conservative tuning hypotheses from pedal figures and low-string partials."""
from bisect import bisect_left
from collections import defaultdict
from pathlib import Path

from .music import Detection, FingeringSettings, tuning_for


def pedal_indices(notes: list[Detection]) -> set[int]:
    """Mark a repeated lower voice alternating with a moving upper voice."""
    recent: dict[int, list[int]] = defaultdict(list)
    result: set[int] = set()
    last_end = 0.0
    for i, note in enumerate(notes):
        simultaneous = (last_end > note.start + .04
                        or (i and note.start - notes[i-1].start < .04)
                        or (i+1 < len(notes) and notes[i+1].start - note.start < .04))
        last_end = max(last_end, note.end)
        if simultaneous or note.bend or note.techniques or note.end-note.start > .18:
            recent.pop(note.pitch, None)
            continue
        hits = recent[note.pitch]
        if hits and note.start - notes[hits[-1]].start > .45:
            hits.clear()
        hits.append(i)
        if len(hits) > 8:
            hits.pop(0)
        if len(hits) < 4:
            continue
        # Reject tremolo on a static chord. Require at least two distinct
        # intervening pitches, separated in time from either pedal attack.
        returns = 0
        melody = set()
        for a, b in zip(hits, hits[1:]):
            between = [n.pitch for n in notes[a+1:b] if n.pitch > note.pitch and
                       notes[a].start + .04 < n.start < notes[b].start - .04]
            if between:
                returns += 1
                melody.update(between)
        if returns >= 2 and len(melody) >= 2:
            result.update(hits)
    return result


def open_pedals(notes: list[Detection], tuning: tuple[int, ...]) -> tuple[set[int], dict[int, int]]:
    """Reserve an open string for a rapid pedal when the melody fits above it."""
    pedals = set()
    reserved = {}
    previous = {}
    for i in sorted(pedal_indices(notes)):
        pitch = notes[i].pitch
        if pitch not in tuning[1:]:
            continue
        string = tuning.index(pitch) + 1
        pedals.add(i)
        prior = previous.get(pitch)
        previous[pitch] = i
        if prior is None or notes[i].start - notes[prior].start > .45:
            continue
        for j in range(prior + 1, i):
            event = notes[j]
            if (event.start > notes[prior].start + .04 and event.start < notes[i].start - .04
                    and 0 <= event.pitch - tuning[string-2] <= 24 and not event.techniques and not event.bend):
                reserved[j] = string
    return pedals, reserved


def supported(audio, note: Detection) -> bool:
    """Check a short local spectrum, allowing for a weak fundamental on a distorted guitar."""
    import numpy as np

    rate = audio.samplerate
    offset = round(note.start * rate)
    if offset >= len(audio):
        return False
    audio.seek(offset)
    block = audio.read(round(min(.22, note.end-note.start) * rate), always_2d=True)
    if len(block) < .07 * rate or np.max(np.abs(block)) < 1e-5:
        return False
    size = 1 << (round(rate * .65)).bit_length()
    fft = np.fft.rfft(block * np.hanning(len(block))[:, None], size, axis=0)
    spectrum = np.linalg.norm(fft, axis=1)
    frequency = 440 * 2 ** ((note.pitch - 69) / 12)

    # Resolve each partial against its whole neighbouring semitone. Looking
    # only at the exact FFT bin can miss detuned or short plucked attacks.
    floor = spectrum.max() * .025
    prominent = []
    for h in range(1, 6):
        center = frequency * h * size / rate
        left = round(center * 2 ** (-1/12))
        right = round(center * 2 ** (1/12))
        window = spectrum[left:right+1]
        if len(window) < 3:
            continue
        peak = int(window.argmax())
        cents = 1200 * np.log2((left + peak) / center)
        if abs(cents) < 40 and window[peak] > floor:
            prominent.append(h)
    return len(prominent) >= 3 and any(h % 2 for h in prominent) and any(h % 2 == 0 for h in prominent)


def detect_drop_tuning(ordered: list[Detection], audio_path: Path, base: tuple[int, ...]) -> tuple[int, ...]:
    """Consider a lowered sixth string only with repeated power-chord evidence.

    Bass leakage and octave errors alone must not trigger a drop tuning. Seek
    a root two semitones below the already inferred uniform tuning, accompanied
    by both its fifth and octave at the attack, and confirm the root spectrum
    at several separated attacks. This is a conservative heuristic, not a
    calibrated instrument classifier.
    """
    low = base[-1] - 2
    by_pitch: dict[int, list[float]] = defaultdict(list)
    for note in ordered:
        by_pitch[note.pitch].append(note.start)
    for times in by_pitch.values():
        times.sort()

    def nearby(pitch, onset):
        times = by_pitch[pitch]
        i = bisect_left(times, onset - .06)
        return i < len(times) and times[i] <= onset + .06

    candidates = [note for note in ordered if note.pitch == low and note.end - note.start >= .07
                  and nearby(low + 7, note.start) and nearby(low + 12, note.start)]
    # Collapse near duplicates before counting independent attacks.
    distinct = []
    for note in candidates:
        if not distinct or note.start - distinct[-1].start >= .08:
            distinct.append(note)
    if len(distinct) < 5:
        return base
    import soundfile as sf
    try:
        with sf.SoundFile(audio_path) as audio:
            hits = [note for note in sample(distinct) if supported(audio, note)]
    except (OSError, RuntimeError):
        return base
    if len(hits) >= 3 and hits[-1].start - hits[0].start >= 4:
        return base[:-1] + (low,)
    return base


def tuning_name(tuning: tuple[int, ...]) -> str:
    names = {tuple(p - down for p in tuning_for("guitar")): name
             for down, name in enumerate(("Estándar", "Mi bemol", "Re estándar", "Do# estándar", "Do estándar", "Si estándar"))}
    for down, name in enumerate(("Drop D", "Drop C#", "Drop C", "Drop B", "Drop A#", "Drop A")):
        uniform = tuple(p - down for p in tuning_for("guitar"))
        names[uniform[:-1] + (uniform[-1] - 2,)] = name
    return names.get(tuple(tuning), "Personalizada")


def disambiguate_uniform(candidates):
    """Resolve competing hypotheses only with much stronger low-string evidence.

    Each candidate is (tuning, low attacks, supported sample, sample size,
    supported open-sixth hints, distinct upper open strings). Do not infer a
    tuning merely because a different grid has slightly more matches.
    """
    if len(candidates) != 2:
        return None
    strength = lambda c: c[1] * c[2] / max(1, c[3])
    winner, runner = sorted(candidates, key=strength, reverse=True)
    if (strength(winner) >= 20 and strength(winner) >= 3 * strength(runner)
            and winner[4] >= 6 and winner[4] >= 2 * runner[4] and winner[5] >= 3):
        return winner[0]
    return None

def estimate_tuning(events: list[Detection], audio_path: Path, settings: FingeringSettings,
                    grid_vote: int = 0) -> FingeringSettings:
    """Estimate uniform and well-supported drop tunings for a fresh guitar draft."""
    standard = tuning_for("guitar")
    if settings.tuning != standard or settings.instrument == "bass":
        return settings
    ordered = sorted(events, key=lambda n: n.start)
    pedals = pedal_indices(ordered)
    counts: dict[int, list[Detection]] = defaultdict(list)
    for i in sorted(pedals):
        counts[ordered[i].pitch].append(ordered[i])
    candidates = []
    evidence = []
    for down in (1, 2):
        tuning = tuple(p - down for p in standard)
        low = [n for n in ordered if n.pitch == tuning[-1] and n.end-n.start >= .07]
        upper = [n for p in tuning[:-1] if len(counts[p]) >= 4 for n in counts[p]]
        field = "eb_hint" if down == 1 else "d_hint"
        # A low sixth string alone could also be a drop tuning. Seek
        # corroboration on distinct higher strings in the same grid.
        open_strings = {string for n in ordered if (hint := getattr(n, field))
                        for string, fret in [hint] if 1 <= string < 6 and fret == 0
                        and tuning[string-1] == n.pitch}
        grid = len(open_strings) >= 2 and any(getattr(n, field) == (6, 0) for n in low)
        pedal = len(low) >= 5 and len(upper) >= 4
        if not (pedal or (grid and len(low) >= 2)):
            continue
        import soundfile as sf
        try:
            with sf.SoundFile(audio_path) as audio:
                bass_hits = [n for n in sample(low) if supported(audio, n)]
                if (grid and len(bass_hits) >= 2 and bass_hits[-1].start - bass_hits[0].start >= 1
                        and any(getattr(n, field) == (6, 0) for n in bass_hits)):
                    candidates.append(tuning)
                    evidence.append((tuning, len(low), len(bass_hits), len(sample(low)),
                                     sum(getattr(n, field) == (6, 0) for n in bass_hits), len(open_strings)))
                    continue
                if not pedal or len(bass_hits) < 3 or bass_hits[-1].start - bass_hits[0].start < 2:
                    continue
                support = sum(supported(audio, n) for n in sample(upper))
        except (OSError, RuntimeError):
            return settings
        if support >= 3 and len(upper) > sum(len(counts[p]) for p in standard[:-1]):
            candidates.append(tuning)
            evidence.append((tuning, len(low), len(bass_hits), len(sample(low)),
                             sum(getattr(n, field) == (6, 0) for n in bass_hits), len(open_strings)))
    if not candidates and grid_vote in (1, 2):
        candidates.append(tuple(p - grid_vote for p in standard))
    if len(candidates) > 1:
        preferred = disambiguate_uniform(evidence)
        if preferred is None:
            return settings
        candidates = [preferred]
    base = candidates[0] if candidates else standard
    tuning = detect_drop_tuning(ordered, audio_path, base)
    return settings.model_copy(update={"tuning": tuning})



def suspected_low_pitch(events: list[Detection], audio_path: Path, settings: FingeringSettings) -> int | None:
    """Flag persistent pitches below the chosen guitar range, without guessing a tuning.

    Strong spectral evidence can still be bass leakage; never automatically
    change pitches or assign a particular tuning from this warning alone.
    """
    if settings.instrument == "bass" or len(events) < 60:
        return None
    low = defaultdict(list)
    for note in sorted(events, key=lambda n: n.start):
        if 28 <= note.pitch < min(settings.tuning) and note.end - note.start >= .07:
            low[note.pitch].append(note)
    # Dense two-guitar mixtures can contain thousands of events. A genuinely
    # recurring low string may be diluted below the previous 5% threshold.
    # The relaxed route requires repeated coincident fifths with confirmed
    # spectra, not just a low pitch or a single bass-leakage attack.
    normal = max(20, .05 * len(events))
    dense = max(40, .025 * len(events))
    candidates = [(pitch, notes) for pitch, notes in low.items()
                  if (len(notes) >= normal or len(notes) >= dense)
                  and notes[-1].start - notes[0].start >= 8]
    if not candidates:
        return None
    times = defaultdict(list)
    for note in sorted(events, key=lambda n: n.start):
        times[note.pitch].append(note.start)

    def fifth_at(note):
        fifths = times[note.pitch + 7]
        i = bisect_left(fifths, note.start - .06)
        return i < len(fifths) and fifths[i] <= note.start + .06

    import soundfile as sf
    try:
        with sf.SoundFile(audio_path) as audio:
            for pitch, notes in sorted(candidates, key=lambda p: len(p[1]), reverse=True):
                checks = sample(notes)
                hits = [n for n in checks if supported(audio, n)]
                if len(hits) < 12 or len(hits) < .5 * len(checks) or hits[-1].start - hits[0].start < 8:
                    continue
                if len(notes) >= normal:
                    return pitch
                chord_hits = [n for n in hits if fifth_at(n)]
                if (len(hits) >= .55 * len(checks) and len(chord_hits) >= 12
                        and len(chord_hits) >= .6 * len(hits)
                        and chord_hits[-1].start - chord_hits[0].start >= 8):
                    return pitch
    except (OSError, RuntimeError):
        pass
    return None

def sample(notes: list[Detection]):
    # Cover the whole recording, including the end, with bounded FFT work.
    if len(notes) <= 48:
        return notes
    return [notes[i * (len(notes)-1) // 47] for i in range(48)]
