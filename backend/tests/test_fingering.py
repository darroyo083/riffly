import pytest

from backend.riffly.fingering import finger_notes, physically_playable
from backend.riffly.music import Detection, FingeringSettings, tuning_for


def event(pitch, start, end, **evidence):
    return Detection(pitch=pitch, start=start, end=end, **evidence)


def test_search_anticipates_notes_on_the_only_available_string():
    settings = FingeringSettings(instrument="electric", tuning=tuning_for("guitar"))
    events = [event(45, 0, 0.9), event(40, 0.1, 0.4)]
    result = finger_notes(events, settings)
    assert result.unplaced_notes == 0
    assert [(n.string, n.fret, n.start, n.end) for n in result.notes] == [(5, 0, 0, 0.9), (6, 0, 0.1, 0.4)]


def test_short_same_string_overlap_preserves_a_repeated_attack_and_other_sustains():
    settings = FingeringSettings(instrument="bass", tuning=tuning_for("bass"))
    detections = [event(28, 0.00, 0.15), event(43, 0.02, 0.49), event(28, 0.12, 0.38)]
    result = finger_notes(detections, settings)
    assert result.unplaced_notes == 0
    assert [(n.start, n.end) for n in result.notes] == [(0, 0.12), (0.02, 0.49), (0.12, 0.38)]
    assert [n.string for n in result.notes if n.start != 0.02] == [4, 4]


def test_arpeggio_can_release_a_short_fretted_tail_on_another_string():
    settings = FingeringSettings(instrument="electric", tuning=tuning_for("guitar"))
    events = [event(41, 0, 0.15), event(82, 0.12, 0.3)]
    result = finger_notes(events, settings)
    assert result.unplaced_notes == 0
    assert [(n.string, n.fret, n.start, n.end) for n in result.notes] == [(6, 1, 0, 0.12), (1, 18, 0.12, 0.3)]


@pytest.mark.parametrize(("start", "end"), [(0.01, 0.045), (0.12, 0.6)])
def test_simultaneous_attacks_and_long_sustains_still_require_playable_positions(start, end):
    settings = FingeringSettings(instrument="electric", tuning=tuning_for("guitar"))
    events = [event(41, 0, end), event(82, start, 0.3), event(39, 0.8, 1)]
    result = finger_notes(events, settings)
    assert result.unplaced_notes == 2
    assert result.out_of_range_notes == 1
    assert len(result.notes) == 1


def test_evidence_can_prefer_a_string_without_changing_detected_pitch_or_timing():
    settings = FingeringSettings(instrument="electric", tuning=tuning_for("guitar"))
    [rendered] = finger_notes([event(64, 0.2, 0.4, position_hint=(2, 5))], settings).notes
    assert (rendered.string, rendered.fret, rendered.start, rendered.end) == (2, 5, 0.2, 0.4)
    [invalid] = finger_notes([event(64, 0.2, 0.4, position_hint=(3, 5))], settings).notes
    assert settings.tuning[invalid.string - 1] + invalid.fret == 64


def test_position_evidence_yields_to_a_sounding_note_on_the_same_string():
    settings = FingeringSettings(instrument="electric", tuning=tuning_for("guitar"))
    result = finger_notes([event(40, 0, 0.6), event(64, 0.1, 0.3, position_hint=(6, 24))], settings)

    [bass, treble] = result.notes
    assert (bass.string, bass.fret, bass.end) == (6, 0, 0.6)
    assert treble.string != bass.string
    assert settings.tuning[treble.string - 1] + treble.fret == 64


def test_fret_hint_has_more_weight_for_an_isolated_note_than_for_overlapping_notes():
    settings = FingeringSettings(instrument="electric", tuning=tuning_for("guitar"))
    hinted = event(47, 0.2, 0.4, position_hint=(6, 7))
    [rendered] = finger_notes([hinted], settings).notes
    assert (rendered.string, rendered.fret) == (6, 7)

    overlapping = [hinted, event(55, 0.23, 0.48)]
    previous = finger_notes(overlapping, settings, evidence_weight=1.5)
    assert finger_notes(overlapping, settings).notes == previous.notes


@pytest.mark.parametrize("mode", ["auto", "beginner", "authentic", "solo", "rhythm"])
def test_drop_d_preserves_chromatic_input_and_exact_timing(mode):
    tuning = (64, 59, 55, 50, 45, 38)
    settings = FingeringSettings(instrument="electric", tuning=tuning, mode=mode)
    notes = [event(38, 0.12, 0.3), event(44, 0.31, 0.48), event(50, 0.51, 0.7),
             event(58, 0.71, 0.79), event(61, 0.81, 0.99)]
    result = finger_notes(notes, settings)
    written = [(n.start, n.end, tuning[n.string - 1] + n.fret) for n in result.notes]
    assert written == [(n.start, n.end, n.pitch) for n in notes]


def test_sustained_low_bass_notes_are_not_truncated():
    tuning = (43, 38, 33, 28, 23)
    settings = FingeringSettings(instrument="bass", tuning=tuning)
    events = [event(23, 0.1, 0.55), event(23, 0.2, 0.3)]
    result = finger_notes(events, settings)
    assert result.unplaced_notes == 1
    assert (result.notes[0].start, result.notes[0].end) == (0.1, 0.55)
    assert result.notes[0].string == 5


def test_preserves_confirmed_legato_chain_without_inventing_techniques():
    settings = FingeringSettings(instrument="electric", mode="solo", tuning=tuning_for("guitar"))
    notes = [event(64, 0.05, 0.21, techniques=("hammer_on",)),
             event(67, 0.21, 0.28, techniques=("pull_off",)),
             event(64, 0.28, 0.4, techniques=("vibrato",)),
             event(66, 0.5, 0.67)]
    result = finger_notes(notes, settings)
    assert result.unplaced_techniques == 0
    assert [n.techniques for n in result.notes] == [("hammer_on",), ("pull_off",), ("vibrato",), ()]
    assert len({note.string for note in result.notes[:3]}) == 1


def test_physical_reach_and_barre():
    assert physically_playable(((1, 1), (2, 1), (3, 2), (4, 3), (5, 3), (6, 1)), "electric")
    assert not physically_playable(((1, 1), (2, 15)), "electric")
    assert not physically_playable(((1, 2), (1, 3)), "electric")
