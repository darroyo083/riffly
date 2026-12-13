"""Fit the harmonic fret estimator or score it on held-out local recordings."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from backend.riffly.fingering import finger_notes, physically_playable
from backend.riffly.music import Detection, FingeringSettings, tuning_for
from backend.riffly.phrasing import phrase_positions
from backend.riffly.playability import review_positions
from backend.riffly.tabcnn import add_position_evidence, match_attacks
from backend.riffly.timbre import BASE_WEIGHTS, WEIGHTS, vectors
from benchmarks.fingering_compare import match

TUNING = tuning_for("guitar")
SETTINGS = FingeringSettings(tuning=TUNING, instrument="electric")


def read(path):
    raw = json.loads(path.read_bytes())
    return raw["notes"] if isinstance(raw, dict) else raw


def recording(file):
    ref = json.loads(file.read_bytes())
    root = file.parent
    stem = file.name.removesuffix(".reference.json")

    def sibling(ext):
        return root / (stem + "." + ext)

    tab = read(
        sibling("tabcnn.json")
        if sibling("tabcnn.json").exists()
        else sibling("grid0.json")
    )
    assert all(TUNING[n["string"] - 1] + n["fret"] == n["pitch"] for n in ref["notes"])
    for detector in (
        "reference",
        "dettato",
        "medium-guitar",
        "yourmt3",
        "tabcnn",
        "medium-auto",
        "large-auto",
        "raw",
    ):
        source = sibling(detector + ".json")
        if not source.exists():
            continue
        rows = read(source)
        if detector == "raw":
            add_position_evidence(rows, tab)
        events = [Detection.model_validate(n) for n in rows]
        arrangement = finger_notes(
            events, SETTINGS, onset_group=min(0.018, 3 / (ref["bpm"] or 100))
        )
        ns = review_positions(arrangement.notes, SETTINGS)
        if not ns:
            continue
        pred = [{"start": n.start, "pitch": TUNING[n.string - 1] + n.fret} for n in ns]
        obs = [None] * len(ns)
        for i, j in match_attacks(pred, tab):
            obs[i] = (tab[j]["string"], tab[j]["fret"])
        x = vectors(ns, TUNING, obs, sibling("wav"))
        y = np.full(len(ns), -1)
        for i, j in match(ref["notes"], pred):
            y[j] = ref["notes"][i]["fret"]
        yield detector, ns, x, y, obs


def train(root):
    X, Y = [], []
    for folder, pattern in (
        ("holdout", "guitar-techs*"),
        ("development", "egset*"),
        ("confirmation", "guitar-techs*"),
        ("holdout", "P*"),
        ("confirmation", "P*"),
    ):
        for file in sorted((root / folder).glob(pattern + ".reference.json")):
            for _, _, x, y, _ in recording(file):
                X.append(x[y >= 0])
                Y.append(y[y >= 0])
    x, y = np.vstack(X), np.concatenate(Y)
    w = np.linalg.solve(x.T @ x + 200 * np.eye(x.shape[1]), x.T @ y)
    print(len(y), w.tolist(), flush=True)
    np.testing.assert_allclose(w, WEIGHTS, atol=1e-8)


def evaluate(files):
    totals = defaultdict(Counter)
    for file in files:
        for detector, ns, x, y, obs in recording(file):
            before = phrase_positions(
                ns,
                SETTINGS,
                x[:, : len(BASE_WEIGHTS)] @ BASE_WEIGHTS,
                obs,
                contextual=False,
            )
            out = phrase_positions(ns, SETTINGS, x @ WEIGHTS, obs)
            active = []
            for a, b, target in zip(before, out, y, strict=True):
                pitch = TUNING[a.string - 1] + a.fret
                assert pitch == TUNING[b.string - 1] + b.fret
                assert a.model_copy(update={"string": b.string, "fret": b.fret}) == b
                active = [n for n in active if n.end > b.start] + [b]
                assert physically_playable(
                    tuple((n.string, n.fret) for n in active), "electric"
                )
                if target < 0:
                    continue
                high = 64 <= pitch <= 70
                for label in [detector, file.name]:
                    totals[label].update(
                        n=1,
                        old=int(a.fret == target),
                        new=int(b.fret == target),
                        high=high,
                        high_old=int(high and a.fret == target),
                        high_new=int(high and b.fret == target),
                    )
    for label, c in totals.items():
        print(label, dict(c), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", type=Path)
    parser.add_argument("files", type=Path, nargs="*")
    args = parser.parse_args()
    if args.train:
        train(args.train)
    if args.files:
        evaluate(args.files)
