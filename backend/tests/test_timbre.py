import numpy as np
import soundfile as sf

from backend.riffly.music import FingeringSettings, Note
from backend.riffly.phrasing import phrase_positions
from backend.riffly.timbre import WEIGHTS, refine, spectrum, vectors

GUITAR = FingeringSettings(instrument="electric", tuning=(64, 59, 55, 50, 45, 40))


def melody():
    return [
        Note(start=0.1 * i, end=0.1 * i + 0.09, string=1, fret=f)
        for i, f in enumerate((5, 3, 5, 3, 5, 3, 5, 3, 5, 3))
    ]


def test_revoice_without_changing_attacks_or_forcing_low_first_string():
    old = melody()
    upper = phrase_positions(old, GUITAR, [n.fret + 5 for n in old])
    assert all(n.string == 2 for n in upper)
    assert phrase_positions(upper, GUITAR, [n.fret for n in old]) == upper
    for a, b in zip(old, upper, strict=True):
        assert a.model_copy(update={"string": 2, "fret": a.fret + 5}) == b


def test_links_open_strings_bends_and_sustains_are_preserved():
    old = melody()
    old[0].techniques = ("pull_off",)
    old[2].bend = 1
    old[3].fret = 0
    old.insert(4, Note(start=0.38, end=1, string=2, fret=7))
    new = phrase_positions(old, GUITAR, [10] * len(old))
    assert new[:4] == old[:4]
    for n in new:
        held = [m.string for m in new if m.start <= n.start < m.end]
        assert len(set(held)) == len(held)


def test_silent_missing_and_truncated_audio_fall_back(tmp_path):
    p = tmp_path / "guitar.wav"
    old = melody()
    assert refine(old, GUITAR, p, []) == old
    sf.write(p, np.zeros(2000), 16000)
    assert refine(old, GUITAR, p, []) == old
    assert (
        refine(old, GUITAR.model_copy(update={"instrument": "acoustic"}), p, []) == old
    )


def test_spectrum_is_gain_invariant_and_feature_shape_matches_fit(tmp_path):
    p = tmp_path / "guitar.wav"
    t = np.arange(16000) / 16000
    frames = []
    for level in (0.8, 0.05):
        sf.write(p, level * np.sin(440 * 2 * np.pi * t), 16000, subtype="FLOAT")
        with sf.SoundFile(p) as audio:
            frames.append(spectrum(audio, 0, 0.1, 69))
    np.testing.assert_allclose(*frames, atol=0.001)
    assert np.argmax(frames[0]) == 0
    old = melody()
    x = vectors(old, GUITAR.tuning, [None] * len(old), p)
    assert x.shape == (len(old), len(WEIGHTS))
    assert np.isfinite(x).all()


def test_isolated_open_can_follow_fretted_phrase_but_pedal_stays_open():
    notes = [
        Note(start=i * 0.1, end=i * 0.1 + 0.09, string=2, fret=6)
        for i in range(10)
    ]
    notes[4] = notes[4].model_copy(update={"string": 1, "fret": 0})
    targets = [6] * 10
    targets[4] = 5
    assert phrase_positions(notes, GUITAR, targets, contextual=False)[4] == notes[4]
    new = phrase_positions(notes, GUITAR, targets)
    assert new[4] == notes[4].model_copy(update={"string": 2, "fret": 5})
    for i in (2, 6):
        notes[i] = notes[i].model_copy(update={"string": 1, "fret": 0})
        targets[i] = 5
    revised = phrase_positions(notes, GUITAR, targets)
    assert all(revised[i] == notes[i] for i in (2, 4, 6))
