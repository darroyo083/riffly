import numpy as np
import pytest
import soundfile as sf

from backend.riffly.music import Detection, default_fingering
from backend.riffly.pipeline import arrange_score
from backend.riffly.tuning import estimate_tuning, pedal_indices


def fixture(path, shift=0, audio_shift=None):
    rate = 22050
    audio = np.zeros(7 * rate)
    sequence = [(float(i), 40) for i in range(5)]
    sequence.extend((5+i*.1, p) for i, p in enumerate([59, 64, 59, 67, 59, 66, 59, 69, 59]))
    events = []
    for start, pitch in sequence:
        length = .2 if start < 5 else .09
        events.append(Detection(start=start, end=start+length, pitch=pitch-shift))
        t = np.arange(round(rate*length))/rate
        hz = 440 * 2 ** ((pitch-(shift if audio_shift is None else audio_shift)-69)/12)
        signal = sum(np.sin(t*2*np.pi*hz*h)/h for h in range(1,6))
        audio[round(start*rate):round(start*rate)+len(t)] = .3*signal
    sf.write(path, audio, rate)
    return events


@pytest.mark.parametrize('down', [0, 1, 2])
def test_estimated_tuning_preserves_pitch_and_uses_open_pedal(tmp_path, down):
    wav = tmp_path / 'guitar.wav'
    events = fixture(wav, down)
    settings = estimate_tuning(events, wav, default_fingering('guitar'))
    assert settings.tuning == tuple(p-down for p in (64, 59, 55, 50, 45, 40))
    notes = arrange_score(events, 150, settings).notes
    assert [(n.start, settings.tuning[n.string-1]+n.fret) for n in notes] == [(n.start, n.pitch) for n in events]
    assert all(n.string == 2 and n.fret == 0 for n in notes[5::2])
    assert all(n.string == 1 for n in notes[6::2])


@pytest.mark.parametrize('down', [1, 2])
def test_disagreement_missing_evidence_and_manual_settings(tmp_path, down):
    path = tmp_path / 'control.wav'
    settings = default_fingering('guitar')
    events = fixture(path, down, audio_shift=0)
    assert estimate_tuning(events, path, settings) == settings
    events = fixture(path, down)
    assert estimate_tuning(events[:5], path, settings) == settings
    assert estimate_tuning(events[5:], path, settings) == settings
    assert estimate_tuning(events, tmp_path / 'missing.wav', settings) == settings
    for other in (default_fingering('bass'), settings.model_copy(update={'tuning': (64,59,55,50,45,38)})):
        assert estimate_tuning(events, path, other) == other


def test_chord_strums_are_not_pedal_figures(tmp_path):
    events = fixture(tmp_path / 'riff.wav')[5:]
    chords = sorted(events + [n.model_copy(update={'start':n.start+.01,'pitch':n.pitch+4})
                              for n in events], key=lambda e:e.start)
    assert not pedal_indices(chords)
