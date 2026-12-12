"""Read string and fret evidence from the CC BY GuitarProFX TabCNN export."""

from bisect import bisect_left, bisect_right
from collections import defaultdict


def tabcnn_notes(audio, model_path, *, down=0):
    import librosa
    import numpy as np
    import onnxruntime as ort

    if down not in (0, 1, 2):
        raise ValueError("Unsupported tuning offset")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(str(model_path), sess_options=options, providers=["CPUExecutionProvider"])
    mono, _ = librosa.load(audio, sr=22050)
    # Move the frequency grid, keeping the original attack times and samples.
    grid = {"fmin": librosa.note_to_hz("C1") * 2 ** (-down / 12)} if down else {}
    cqt = np.abs(librosa.cqt(mono, sr=22050, hop_length=512, n_bins=192, bins_per_octave=24, **grid))
    db = librosa.amplitude_to_db(cqt, ref=np.max)
    features = (db - db.min()) / max(1e-9, db.max() - db.min())
    padded = np.pad(features, ((0, 0), (4, 4)))
    windows = np.lib.stride_tricks.sliding_window_view(padded, 9, axis=1).transpose(1, 0, 2)
    classes = []
    for start in range(0, len(windows), 64):
        frames = windows[start:start + 64, :, :, None].astype(np.float32)
        classes.append(session.run(None, {"input": frames})[0].argmax(axis=2))
    frets = np.concatenate(classes)
    step = 512 / 22050
    duration = len(mono) / 22050
    notes = []
    for string, base_pitch in enumerate((40, 45, 50, 55, 59, 64)):
        values = np.pad(frets[:, string], (0, 1))
        changes = np.flatnonzero(np.diff(values, prepend=0))
        for start, end in zip(changes[:-1], changes[1:]):
            fret = int(values[start]) - 1
            onset = float(start * step)
            if fret >= 0 and onset < duration:
                notes.append({"start": onset, "end": min(duration, float(end * step)), "pitch": base_pitch + fret - down,
                              "fret": fret, "string": 6 - string})
    return notes


def match_attacks(detections, tablature):
    by_pitch = defaultdict(list)
    for index, note in enumerate(tablature):
        by_pitch[note["pitch"]].append((note["start"], index))
    for group in by_pitch.values():
        group.sort()
    candidates = []
    for index, note in enumerate(detections):
        onset = note["start"]
        group = by_pitch[note["pitch"]]
        left = bisect_left(group, (onset - 0.05, -1))
        right = bisect_right(group, (onset + 0.05, len(tablature)))
        candidates.extend((abs(time - onset), index, j) for time, j in group[left:right])
    assigned = set()
    used = set()
    for _, index, j in sorted(candidates):
        if index in assigned or j in used:
            continue
        assigned.add(index)
        used.add(j)
        yield index, j


def add_position_evidence(detections, tablature):
    for index, j in match_attacks(detections, tablature):
        detections[index]["position_hint"] = [tablature[j]["string"], tablature[j]["fret"]]
    return detections


def grid_vote(detections, grids):
    """Compare the same detector with all grids before any consensus filtering."""
    def weight(note):
        return min(1.0, max(0.0, (note["end"] - note["start"]) / .16))

    if len(grids) != 3 or not all(grids) or len(detections) < 12:
        return 0
    mass = sum(map(weight, detections))
    scores = []
    for tab in grids:
        pairs = list(match_attacks(detections, tab))
        shared = sum(min(weight(detections[i]), weight(tab[j])) for i, j in pairs)
        scores.append((2 * shared / max(.001, mass + sum(map(weight, tab))), len(pairs)))
    winner, runner, _ = sorted(range(3), key=lambda i: scores[i][0], reverse=True)
    best, count = scores[winner]
    if (count < 10 or best < .50 or best - scores[0][0] < .08
            or best - scores[runner][0] < .02):
        return 0
    return winner


def attach_grids(data):
    """Keep alternative strings out of pitch consensus and align after filtering."""
    for field, tab in data.pop("grids", {}).items():
        if field not in ("eb_hint", "d_hint"):
            continue
        for key in ("notes", "original_notes"):
            notes = data.get(key, [])
            for i, j in match_attacks(notes, tab):
                notes[i][field] = [tab[j]["string"], tab[j]["fret"]]
