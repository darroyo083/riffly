import pytest

from backend.riffly.fingering import finger_notes, release_repeats, repeat_cost
from backend.riffly.music import Detection, default_fingering
from backend.riffly.tabcnn import grid_vote
from backend.riffly.tuning import estimate_tuning


def attacks(length=.18):
    return [dict(start=i*.25, end=i*.25+length, pitch=52+i%6) for i in range(20)]


def test_grid_vote_requires_unique_sustained_agreement():
    raw = attacks()
    noise = attacks(.02)
    assert grid_vote(raw, [noise, raw, noise]) == 1
    assert grid_vote(raw, [noise, noise, raw]) == 2
    assert grid_vote(raw, [noise, raw, raw]) == 0
    assert grid_vote(raw, [raw, raw, noise]) == 0
    assert grid_vote(raw, [[], noise, raw]) == 0
    assert grid_vote(raw[:8], [noise, noise, raw[:8]]) == 0
    assert grid_vote(raw, [noise, raw[:8], noise]) == 0


def test_no_low_string_required_and_manual_tuning_protected(tmp_path):
    events = [Detection(**row) for row in attacks()]
    settings = default_fingering('guitar')
    shifted = estimate_tuning(events, tmp_path/'unused.wav', settings, 1)
    assert shifted.tuning == (63,58,54,49,44,39)
    assert estimate_tuning(events, tmp_path/'unused.wav', shifted, 2) == shifted
    bass = default_fingering('bass')
    assert estimate_tuning(events, tmp_path/'unused.wav', bass, 2) == bass


def test_reattack_keeps_both_attacks_without_imposing_a_second_string():
    first = Detection(pitch=53, start=0, end=.22)
    second = Detection(pitch=53, start=.10, end=.26)
    notes = finger_notes([first,second], default_fingering('guitar')).notes
    assert [(n.start,n.end) for n in notes] == [(0,.1),(.1,.26)]
    assert notes[0].string == notes[1].string
    assert first.end == .22
    assert repeat_cost(first, second, .1) > 0


@pytest.mark.parametrize('change', [dict(bend=1), dict(techniques=('slide',)),
                                    dict(position_hint=(5,8)), dict(end=.8)])
def test_protect_technique_unison_and_sustained_notes(change):
    first = Detection(pitch=53, start=0, end=.22).model_copy(update=change)
    second = Detection(pitch=53, start=.10, end=.26, position_hint=(4,3))
    assert release_repeats([first,second]) == [first,second]


def test_repeated_chord_is_preserved():
    a = Detection(pitch=53, start=0, end=.22)
    b = Detection(pitch=53, start=.10, end=.26)
    notes = [a,b,b.model_copy(update={'pitch':60})]
    assert release_repeats(notes) == notes
