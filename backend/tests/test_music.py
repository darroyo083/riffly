import pytest

from backend.riffly.music import Detection, Note, allocate_frets, tuning_for
from backend.riffly.pipeline import filter_role


def event(pitch, start=0.5, end=0.9):
    return Detection(pitch=pitch, start=start, end=end, confidence=0.9)


def test_guitar_chord_uses_six_distinct_strings_and_preserves_pitches():
    tuning = tuning_for("guitar")
    chord = [40, 47, 52, 55, 59, 64]
    notes = allocate_frets([event(pitch) for pitch in chord], tuning)
    assert sorted(tuning[note.string - 1] + note.fret for note in notes) == chord
    assert len({note.string for note in notes}) == 6


def test_repeat_shortens_previous_note_on_same_bass_string():
    tuning = tuning_for("bass")
    notes = allocate_frets([event(28), event(28, 0.7, 1.0)], tuning)
    assert [(note.string, note.fret) for note in notes] == [(4, 0), (4, 0)]
    assert notes[0].end == notes[1].start


def test_filters_are_explicit_heuristics():
    notes = [event(45), event(64), event(69, 1, 1.3)]
    assert [note.pitch for note in filter_role(notes, "lead")] == [64, 69]
    assert [note.pitch for note in filter_role(notes, "rhythm")] == [45, 64]


def test_invalid_duration_is_rejected():
    with pytest.raises(ValueError):
        Note(start=1, end=0.9, string=2, fret=3)
