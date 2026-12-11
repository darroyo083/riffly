from benchmarks.music_routing import route


def event(pitch, start):
    return {"pitch": pitch, "start": start, "end": start + 0.1}


def test_keeps_dettato_when_yourmt3_misses_most_events():
    current = [event(pitch, 0) for pitch in (40, 45, 50)]
    candidate = current[:2]

    assert route(current, candidate, candidate) == (current, current, "dettato")


def test_recovers_only_unmatched_attacks_confirmed_by_tabcnn():
    current = [event(52, start) for start in (0, 0.2, 0.4, 0.6)]
    candidate = [event(52, start) for start in (0.01, 0.21, 0.41)]
    evidence = [event(52, start) for start in (0.02, 0.58)]

    assert route(current, candidate, evidence) == (candidate, candidate + [current[-1]], "yourmt3")
