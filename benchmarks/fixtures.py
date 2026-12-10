"""Original procedural audio with known string, fret, onsets and bends."""
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

RATE = 44100
GUITAR = (64, 59, 55, 50, 45, 40)
BASS = (43, 38, 33, 28)
DURATION = 8.5


def create_fixtures(folder: Path) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    riff = [(0.5 + index * 0.5, 0.32, string, fret, 0) for index, (string, fret) in enumerate(
        [(6, 0), (6, 3), (6, 5), (5, 2), (5, 5), (4, 2), (4, 5), (3, 2),
         (3, 4), (2, 3), (2, 5), (1, 3), (1, 5), (1, 7)]
    )]
    solo = [(start, length, string, fret, 2 if index in {5, 9} else 0)
            for index, (start, length, string, fret, _) in enumerate(riff)]
    chords = [(0.5 + index * 0.875 + offset * 0.007, 0.56, string, fret, 0)
              for index, voicing in enumerate([
                  [(6, 0), (5, 2), (4, 2), (3, 0), (2, 0), (1, 0)],
                  [(5, 3), (4, 2), (3, 0), (2, 1), (1, 0)],
                  [(6, 3), (5, 2), (4, 0), (3, 0), (2, 0), (1, 3)],
                  [(4, 0), (3, 2), (2, 3), (1, 2)],
              ] * 2) for offset, (string, fret) in enumerate(voicing)]
    bass = [(0.5 + index * 0.5, 0.3, 4, fret, 0)
            for index, fret in enumerate([0, 0, 8, 8, 3, 3, 10, 10] * 2)]
    rng = np.random.default_rng(42)

    def render(events, tuning):
        pcm = np.zeros(round(RATE * DURATION))
        notes = []
        for start, duration, string, fret, bend in events:
            length = round(duration * RATE)
            t = np.arange(length) / RATE
            pitch = tuning[string - 1] + fret
            bend_curve = bend * np.clip((t / duration - 0.2) / 0.48, 0, 1)
            phase = np.cumsum(440 * 2 ** ((pitch + bend_curve - 69) / 12)) * (2 * np.pi / RATE)
            tone = sum(np.sin(partial * phase + rng.uniform(0, 0.35)) * partial ** -1.35
                       * np.exp(-t * (4 + partial)) for partial in range(1, 11))
            tone *= np.minimum(1, t / 0.004) * np.minimum(1, (duration - t) / 0.025)
            tone += rng.normal(0, 0.008, length) * np.exp(-t * 95)
            offset = round(start * RATE)
            pcm[offset:offset+length] += tone * 0.14
            notes.append(dict(start=start, end=start + duration, pitch=pitch,
                              bend=bend, string=string, fret=fret))
        return pcm, notes

    riff_audio, riff_notes = render(riff, GUITAR)
    chord_audio, chord_notes = render(chords, GUITAR)
    solo_audio, solo_notes = render(solo, GUITAR)
    bass_audio, bass_notes = render(bass, BASS)
    drums = np.zeros_like(riff_audio)
    beat = np.arange(RATE // 5) / RATE
    for index in range(16):
        start = round((0.5 + index * 0.5) * RATE)
        drums[start:start+len(beat)] += (
            0.2 * np.sin(2 * np.pi * (55 * beat + 3 * (1 - np.exp(-20 * beat)))) * np.exp(-30 * beat)
            + rng.normal(0, 0.09, len(beat)) * np.exp(-45 * beat)
        )
    cases = {
        "riff": (riff_audio, riff_notes, "guitar"),
        "chords": (chord_audio, chord_notes, "guitar"),
        "solo": (np.tanh(solo_audio * 5) * 0.45, solo_notes, "guitar"),
        "bass": (bass_audio, bass_notes, "bass"),
        "mix": (np.clip(0.7 * chord_audio + 0.8 * bass_audio + drums, -0.95, 0.95), chord_notes, "guitar"),
    }
    manifest = {}
    for name, (audio, notes, instrument) in cases.items():
        sf.write(folder / f"{name}.wav", np.column_stack((audio, audio)), RATE)
        manifest[name] = dict(track=instrument, notes=notes, duration=DURATION)
    (folder / "reference.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


if __name__ == "__main__":
    create_fixtures(Path(sys.argv[1]))
