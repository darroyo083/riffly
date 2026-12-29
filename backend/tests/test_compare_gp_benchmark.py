import pytest
from benchmarks.compare_gp import align, compare, merge_unisons, pair, optimal_pair, reference_scope


def note(pitch=52,start=0,string=4,fret=2,track=0):
    return dict(pitch=pitch,start=start,end=start+.1,string=string,fret=fret,track=track)


def test_union_merges_cross_track_unison_but_keeps_same_track_repeat():
    original=[note(),note(start=.005,string=5,fret=7,track=1),note(start=.018,track=0)]
    merged=merge_unisons(original)
    assert len(merged)==2 and merged[0]['positions']=={(4,2),(5,7)}
    assert compare(merged,[note(start=.004,string=5,fret=7,track=1),note(start=.019)])['tab_f1']==1.


def test_time_and_position_are_separate_one_to_one_metrics():
    reference=merge_unisons([note(),note(pitch=55,start=.5)])
    out=[note(start=.01,string=5,fret=7),note(pitch=55,start=.51),note(pitch=55,start=.52)]
    metrics=compare(reference,out)
    assert metrics['true_positive']==2 and metrics['false_positive']==1
    assert metrics['note_f1']==.8 and metrics['tab_f1']==.4


def test_alignment_is_piecewise_and_no_reversal():
    reference=merge_unisons([note(start=2),note(start=5),note(start=10)])
    z=align(reference,[(0,-.1),(4,-.1),(6,-.5)])
    assert [a['start'] for a in z]==pytest.approx([1.9,4.7,9.5])
    with pytest.raises(ValueError):align(reference,[(0,0),(1,-2)])


def test_reference_scope_detects_single_track_and_large_count_mismatch():
    expected=[note()]; actual=[note(start=i*.1) for i in range(3)]
    report=reference_scope(expected,actual,[{"name":"Guitar"}])
    assert report["scope_unverified"] and len(report["warnings"])==2
    assert report["predicted_to_reference_ratio"]==3
    assert "not independently confirmed" in report["interpretation"]


def test_scope_does_not_flag_comparable_track_counts_or_hide_selection():
    tracks=[{"name":"Guitar A"},{"name":"Guitar B"}]
    assert not reference_scope([note()],[note()],tracks)["scope_unverified"]
    assert reference_scope([note()],[note()],tracks,selected_tracks=True)["scope_unverified"]

def test_optimal_pair_recovers_two_rapid_attacks_that_greedy_misses():
    ref = merge_unisons([note(start=0), note(start=.06)])
    pred = [note(start=.04), note(start=.10)]
    assert len(list(pair(ref, pred))) == 1
    assert list(optimal_pair(ref, pred)) == [(0, 0), (1, 1)]
    metrics = compare(ref, pred)
    assert metrics['note_f1'] == 1
    assert metrics['legacy_note_f1'] == .5
    assert metrics['matching_algorithm'] == 'optimal-onset-v2'


def test_optimal_pair_prefers_smallest_total_error():
    ref = [note(start=.10), note(start=.20)]
    pred = [note(start=.08), note(start=.101), note(start=.21)]
    assert list(optimal_pair(ref, pred)) == [(0, 1), (1, 2)]


def test_optimal_matches_brute_force_on_small_random_fixtures():
    from itertools import combinations
    import random
    rng = random.Random(72)
    for _ in range(120):
        ref = [note(start=rng.randrange(12)*.01) for _ in range(rng.randrange(1, 6))]
        pred = [note(start=rng.randrange(12)*.01) for _ in range(rng.randrange(1, 6))]
        a = sorted(range(len(ref)), key=lambda i:(ref[i]['start'],i))
        b = sorted(range(len(pred)), key=lambda j:(pred[j]['start'],j))
        best = (0, 0.)
        for count in range(1, min(len(a),len(b))+1):
            for ai in combinations(a,count):
                for bj in combinations(b,count):
                    errors = [abs(ref[i]['start']-pred[j]['start']) for i,j in zip(ai,bj)]
                    if all(e <= .05000000001 for e in errors):
                        best = max(best,(count,-sum(errors)))
        got = list(optimal_pair(ref,pred, .05000000001))
        assert len(got) == best[0]
        assert -sum(abs(ref[i]['start']-pred[j]['start']) for i,j in got) == pytest.approx(best[1])
