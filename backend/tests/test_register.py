import pytest
from backend.riffly.music import Note, FingeringSettings
from backend.riffly.register import lead_positions


def line():
    return [
        Note(start=i * 0.1, end=i * 0.1 + 0.09, string=1, fret=f, confidence=0.8)
        for i, f in enumerate((3, 5, 3, 2, 3, 5, 3, 2))
    ]


def guitar(down=0):
    return FingeringSettings(
        instrument="electric", tuning=tuple(p - down for p in (64, 59, 55, 50, 45, 40))
    )


@pytest.mark.parametrize("down", [0, 1, 2])
def test_high_line_keeps_every_attack_and_pitch(down):
    settings = guitar(down)
    a = line()
    b = lead_positions(a, settings)
    assert a == line()
    assert any(n.string in (2, 3) for n in b)
    for x, y in zip(a, b, strict=True):
        assert x.model_copy(update=dict(string=y.string, fret=y.fret)) == y
        assert (
            settings.tuning[x.string - 1] + x.fret
            == settings.tuning[y.string - 1] + y.fret
        )


def test_links_bends_and_detector_positions_are_retained():
    a = line()
    a[0].techniques = ("hammer_on",)
    a[2].bend = 1
    assert lead_positions(a, guitar())[:3] == a[:3]
    b = line()
    assert lead_positions(b, guitar(), frozenset({(0.0, 67)}))[0] == b[0]


def test_no_revoicing_of_chords_pedals_or_explicit_other_modes():
    a = line()
    for n in a[1::2]:
        n.fret = 0
        n.string = 2
    assert lead_positions(a, guitar()) == a
    b = line()
    b[0].end = 0.8
    b[0].string = 3
    assert lead_positions(b, guitar()) == b
    for changes in [
        dict(instrument="acoustic"),
        dict(mode="beginner"),
        dict(mode="rhythm"),
        dict(mode="authentic"),
    ]:
        assert lead_positions(line(), guitar().model_copy(update=changes)) == line()
