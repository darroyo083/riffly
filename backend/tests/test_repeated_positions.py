from backend.riffly.fingering import candidate_positions, repeated_position
from backend.riffly.music import Detection, tuning_for

OPTIONS = candidate_positions(64, tuning_for("guitar"))


def attack(t, hint=None, bend=0):
    return Detection(pitch=64, start=t, end=t+.08, position_hint=hint, bend=bend)


def test_two_consistent_observations_can_bridge_a_missing_hint():
    events = [attack(0, (2, 5)), attack(.2), attack(.4, (2, 5))]
    assert repeated_position(events, 1, 0, 3, OPTIONS) == (2, 5)
    assert events[1].position_hint is None
    assert repeated_position(events, 1, 0, 2, OPTIONS) is None
    assert repeated_position(events, 1, 0, 3, ((1, 0),)) is None


def test_conflicting_distant_and_duplicate_attacks_do_not_vote():
    for other in (attack(.4, (1, 0)), attack(4, (2, 5)), attack(.4, (2, 5), bend=1)):
        assert repeated_position([attack(0, (2, 5)), attack(.2), other], 1, 0, 3, OPTIONS) is None
    events = [attack(0, (2, 5)), attack(.01, (2, 5)), attack(.2)]
    assert repeated_position(events, 2, 0, 3, OPTIONS) is None
    events = [attack(0, (2, 5)), attack(.2), attack(.4, (2, 5)), attack(.6, (1, 0))]
    assert repeated_position(events, 1, 0, 4, OPTIONS) is None


def test_never_replace_direct_evidence_or_a_bend():
    for target in (attack(.2, (1, 0)), attack(.2, bend=1)):
        events = [attack(0, (2, 5)), target, attack(.4, (2, 5))]
        assert repeated_position(events, 1, 0, 3, OPTIONS) is None
