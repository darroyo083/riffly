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
BASE_WEIGHTS = (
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


# Ridge fit on paired attacks. The feature order is shared with the benchmark.
WEIGHTS = (
    0.567563955,
    0.522957848,
    0.397394376,
    -0.020404206,
    0.356910443,
    0.437068052,
    0.639544351,
    0.417473234,
    -0.315691654,
    0.357494205,
    0.70901247,
    0.015697309,
    0.280777207,
    -0.503608579,
    0.237825378,
    0.073398121,
    0.704825636,
    -0.217726942,
    0.502309239,
    -0.193900466,
    -0.697775988,
    0.049192564,
    0.01858565,
    0.622775096,
    0.558479313,
    0.214589919,
    0.080446677,
    0.014802391,
    -0.026180938,
    -0.379666473,
    -0.099915528,
    -0.133826581,
    -0.251053504,
    -0.27886137,
    -0.208412709,
    -0.391535123,
    0.20027605,
    0.240184836,
    -0.171116476,
    0.203321966,
    0.559547989,
    -0.041928566,
    -0.574628581,
    0.319362323,
    0.783635381,
    -0.537243852,
    -0.4743842,
    0.301889834,
    0.295264255,
    0.141633786,
    -0.079046923,
    -0.407404611,
    -0.559930781,
    -0.157234499,
    0.045524906,
    0.098198955,
    -0.018017924,
    0.03760867,
    0.232095721,
    0.297411283,
    -0.223723795,
    0.56056633,
    -0.044825933,
    -0.47228051,
    0.106892853,
    -0.11798826,
    -0.354527884,
    -0.083942862,
    -0.132644757,
    -0.413287664,
    -0.356610557,
    0.080020433,
    0.308836081,
    0.500445261,
    0.441180394,
    0.201890871,
    0.315115933,
    -0.246175689,
    0.078371871,
    -0.003096297,
    -0.078898303,
    -0.331531295,
    -0.051827672,
    0.187111056,
    0.046922025,
    -0.01419297,
    0.072911429,
    -0.091286658,
    -0.043109228,
    0.030859176,
    0.301935818,
    -0.173109196,
    0.018059586,
    -0.450976447,
    0.000290239,
    0.488768158,
    0.033175345,
    -0.025337901,
    0.028510395,
    -0.20841378,
    -0.042851694,
    0.158181272,
    -0.080486501,
    0.095867646,
    0.107206788,
    -0.047093766,
    -0.030933467,
    -0.043965873,
    0.047511146,
    -0.233558402,
    0.602773612,
    0.492909393,
    0.053832169,
    -0.330965113,
    -0.314771299,
    -0.646512269,
    -0.137696063,
    0.252031831,
    0.317048838,
    0.124653154,
    -0.083413053,
    -0.007392066,
    -0.05843021,
    -0.078021667,
)


def contextualize(x, notes, tuning):
    """Compare timbre with this take and nearby repeats, without changing pitch."""
    if not notes:
        return np.empty((0, len(WEIGHTS)))
    pitches = np.array([tuning[n.string - 1] + n.fret for n in notes])
    harmonic = x[:, 18:34]
    repeats = np.zeros_like(harmonic)
    stats = np.zeros((len(notes), 10))
    times = np.array([n.start for n in notes])
    for k, n in enumerate(notes):
        window = np.arange(max(0, k - 18), min(len(notes), k + 19))
        nearby = window[abs(times[window] - n.start) < 5]
        same = nearby[pitches[nearby] == pitches[k]]
        repeats[k] = harmonic[same].mean(axis=0)
        frets = x[nearby, 2] * 10
        detected = x[nearby, 5][x[nearby, 11] > 0] * 10
        local = pitches[nearby]
        stats[k] = [
            pitches[k] - np.median(local),
            np.median(frets),
            np.median(detected) if len(detected) else np.median(frets),
            np.std(local),
            np.std(frets),
            np.std(detected) if len(detected) else 0,
            np.mean(x[same, 2]) * 10,
            np.std(x[same, 2]) * 10,
            min(8, len(same)),
            np.max(frets),
        ]
    # The spectral envelope depends on pitch, hand region and fret.
    return np.column_stack(
        (
            x,
            stats / 5,
            repeats,
            harmonic - harmonic.mean(axis=0),
            harmonic * x[:, 1:2],
            harmonic * x[:, 4:5],
            harmonic * x[:, 2:3],
        )
    )


def vectors(notes, tuning, hints, path):
    with sf.SoundFile(path) as audio:
        tones = [
            spectrum(audio, n.start, n.end, tuning[n.string - 1] + n.fret)
            for n in notes
        ]
    return contextualize(
        np.asarray(list(features(notes, tuning, hints, tones))), notes, tuning
    )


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
    if not np.isfinite(x).all() or not x[:, 18:34].any():
        return notes
    return phrase_positions(notes, settings, x @ WEIGHTS, hints)
