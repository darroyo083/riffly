"""Probe electric-guitar technique recognition across two Guitar-TECHS players."""
import argparse
from pathlib import Path

import librosa
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

LABELS = ("Bendings", "Harmonics", "PalmMute", "PinchHarmonics", "Vibrato")
RATE = 16000
HOP = 256


def describe(path):
    audio, _ = librosa.load(path, sr=RATE, duration=160)
    sample_window = RATE * 2
    for offset in range(0, len(audio) - sample_window + 1, sample_window):
        clip = audio[offset:offset + sample_window]
        if np.sqrt(np.mean(clip**2)) < 0.003:
            continue
        rms = librosa.feature.rms(y=clip, frame_length=1024, hop_length=HOP)[0]
        mfcc = librosa.feature.mfcc(y=clip, sr=RATE, n_mfcc=12, n_fft=1024, hop_length=HOP)
        voiced = rms >= np.max(rms) * 0.16
        if voiced.sum() < 12:
            continue
        spectrum = np.concatenate((mfcc[:, voiced].mean(axis=1), mfcc[:, voiced].std(axis=1)))
        frequency = librosa.yin(clip, fmin=75, fmax=1350, sr=RATE, frame_length=1024, hop_length=HOP)
        pitch = 12 * np.log2(frequency)
        increments = np.diff(pitch)[voiced[1:] & voiced[:-1]]
        if len(increments) < 5:
            continue
        motion = np.abs(increments)
        amplitude = rms[voiced] / np.max(rms)
        curve = np.concatenate((
            np.quantile(motion, (0.25, 0.5, 0.75, 0.9)),
            np.quantile(amplitude, (0.1, 0.5, 0.9)),
            [np.mean(increments > 0.08), np.mean(increments < -0.08), voiced.mean()],
        ))
        yield spectrum, np.concatenate((spectrum, curve))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    data = {}
    for player in ("P1", "P2"):
        groups = [list(describe(args.folder / f"{player}-{label}.wav")) for label in LABELS]
        records = [row for group in groups for row in group]
        data[player] = (records, [label for label, group in zip(LABELS, groups) for _ in group])
    train, labels = data["P1"]
    test, expected = data["P2"]
    for index, name in enumerate(("MFCC", "MFCC + pitch trajectory")):
        model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=500, class_weight="balanced"))
        model.fit([row[index] for row in train], labels)
        predicted = model.predict([row[index] for row in test])
        print(name)
        print(classification_report(expected, predicted, labels=LABELS, zero_division=0))
        print(confusion_matrix(expected, predicted, labels=LABELS))


if __name__ == "__main__":
    main()
