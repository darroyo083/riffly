"""Estimate fret location from harmonic balance and fixed score context."""

import numpy as np
import soundfile as sf


def spectrum(audio, start, end, pitch):
    sr = audio.samplerate
    first = round(start * sr)
    if first >= len(audio):
        return [0.0] * 16
    audio.seek(first)
    x = audio.read(round(sr * min(0.145, max(0.06, end - start))), always_2d=True).mean(
        axis=1
    )
    if len(x) < sr * 0.03:
        return [0.0] * 16
    f = 440 * 2 ** ((pitch - 69) / 12)
    size = 1 << (len(x) * 2 - 1).bit_length()
    fft = np.abs(np.fft.rfft(x * np.hanning(len(x)), size))
    centers = f * size / sr * np.arange(1, 17)
    bands = np.maximum(0.032 * centers, 1.3 * size / len(x))
    power = np.array(
        [
            fft[max(1, round(a - b)) : round(a + b) + 1].max(initial=0.0)
            for a, b in zip(centers, bands)
        ]
    )
    db = np.log(np.maximum(power, 0.01 * power.max() + 1.0e-9))
    return (db - db.mean()).tolist()


def features(notes, tuning, observed, tones):
    pitches = [tuning[n.string - 1] + n.fret for n in notes]
    for k, n in enumerate(notes):
        window = range(max(0, k - 12), min(len(notes), k + 13))
        nearby = [i for i in window if abs(notes[i].start - n.start) < 3]
        anchors = [observed[i][1] for i in nearby if observed[i]]
        repeats = [
            observed[i][1] for i in nearby if observed[i] and pitches[i] == pitches[k]
        ]

        def avg(values, default=0):
            return sum(values) / len(values) if values else default

        ps = sorted(pitches[i] - tuning[2] for i in nearby)
        mid = avg(ps)
        hand = avg([notes[i].fret for i in nearby])
        region = avg(anchors, hand)
        hint = observed[k][1] if observed[k] else region
        base = [
            1.0,
            (pitches[k] - tuning[2]) / 10,
            n.fret / 10,
            hand / 10,
            region / 10,
            hint / 10,
            avg(repeats, region) / 10,
            mid / 10,
            ps[0] / 10,
            ps[-1] / 10,
            len(anchors) / len(nearby),
            float(observed[k] is not None),
            sum(notes[i].fret == 0 for i in nearby) / len(nearby),
            min(1, n.end - n.start),
            sum(notes[i].end > n.start and i < k for i in nearby) / 3,
            float(n.fret == 0),
            float(n.string == 1),
            float(n.string == 2),
        ]
        yield base + list(tones[k])


# Ridge coefficients for the 18 context and 16 relative spectral features.
# Reproduction and data attribution in docs/practica.md.
WEIGHTS = (
    1.106400548,
    0.630365585,
    1.257994261,
    0.378354745,
    0.222961228,
    0.394087564,
    0.865852951,
    0.719432685,
    -0.730933588,
    0.740610599,
    1.121068897,
    -0.158294467,
    0.531432867,
    -0.29857747,
    0.256154614,
    -0.110661959,
    0.756504026,
    -0.29937102,
    1.044356703,
    -0.935579484,
    -0.523911283,
    0.630833674,
    0.473098917,
    0.218752879,
    0.076019532,
    -0.583447181,
    -0.615512639,
    -0.46813116,
    -0.357808104,
    -0.276693889,
    0.202120649,
    0.631500244,
    0.363814319,
    0.120586824,
)


def vectors(notes, tuning, hints, path):
    with sf.SoundFile(path) as audio:
        tones = [
            spectrum(audio, n.start, n.end, tuning[n.string - 1] + n.fret)
            for n in notes
        ]
    return np.asarray(list(features(notes, tuning, hints, tones)))


def refine(notes, settings, path, events):
    from .phrasing import phrase_positions

    if (
        settings.instrument != "electric"
        or settings.mode not in ("auto", "solo")
        or len(notes) < 8
    ):
        return notes
    t = settings.tuning
    by_attack = {}
    for e in events:
        for hint in (e.position_hint, e.eb_hint, e.d_hint):
            if hint and 1 <= hint[0] <= len(t) and t[hint[0] - 1] + hint[1] == e.pitch:
                by_attack[e.start, e.pitch] = hint
                break
    hints = [by_attack.get((n.start, t[n.string - 1] + n.fret)) for n in notes]
    try:
        x = vectors(notes, t, hints, path)
    except (OSError, sf.LibsndfileError):
        return notes
    if not np.isfinite(x).all() or not x[:, 18:].any():
        return notes
    return phrase_positions(notes, settings, x @ WEIGHTS, hints)
