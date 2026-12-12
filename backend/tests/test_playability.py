from collections import Counter

from backend.riffly.music import Note, default_fingering
from backend.riffly.playability import review_positions


def melody():
    return [
        Note(start=i * 0.1, end=i * 0.1 + 0.09, string=1, fret=fret)
        for i, fret in enumerate([8, 5, 10, 5, 8, 5])
    ]


def test_five_fret_return_can_be_played_across_two_strings():
    settings = default_fingering("guitar")
    notes = melody()
    result = review_positions(notes, settings)

    def attacks(events):
        return Counter((n.start, n.end, settings.tuning[n.string - 1] + n.fret) for n in events)

    assert attacks(notes) == attacks(result)
    assert notes == melody()
    assert max(abs(a.fret - b.fret) for a, b in zip(result, result[1:])) < 5
    assert result[0] == notes[0] and result[-1] == notes[-1]


def test_keep_open_pedal_and_link_targets():
    settings = default_fingering("guitar")
    notes = melody()
    notes[0].techniques = ("hammer_on",)
    notes[1].string = 2
    notes[3].string = 2
    notes[3].fret = 0
    result = review_positions(notes, settings)
    assert result[:3] == notes[:3]
    assert result[3] == notes[3]
    assert review_positions(notes, default_fingering("rhythm")) == notes


def test_sustained_arpeggio_cannot_lose_a_string():
    settings = default_fingering("guitar")
    notes = melody()
    notes[0].string = 2
    notes[0].end = 0.59
    assert review_positions(notes, settings) == notes
