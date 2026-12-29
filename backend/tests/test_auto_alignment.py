import pytest
from benchmarks.auto_alignment import estimate_affine
from benchmarks.compare_gp import align, compare


def test_affine_recovers_drift_on_held_out_pitches():
    # Synthetic timed events, not a reconstruction of music. Alternating pitch classes.
    ref=[{'start':i*.81,'end':i*.81+.1,'pitch':48+(i*7)%21} for i in range(90)]
    pred=[{**n,'start':n['start']*1.022+.43,'end':n['end']*1.022+.43} for n in ref]
    result=estimate_affine(ref,pred,max_offset=3)
    assert result['scale']==pytest.approx(1.022,abs=.002)
    assert result['offset_seconds']==pytest.approx(.43,abs=.04)
    transformed=align(ref,result['anchors'])
    hold=[n for n in transformed if n['pitch']%2==1]; obs=[n for n in pred if n['pitch']%2==1]
    assert compare(hold,obs,.05)['note_f1']>.95


def test_alignment_refuses_insufficient_or_incompatible_data():
    with pytest.raises(ValueError,match='few'):estimate_affine([],[])
    a=[{'start':i*.7,'end':i*.7+.1,'pitch':40} for i in range(30)]
    b=[{**n,'pitch':42} for n in a]
    with pytest.raises(ValueError,match='common'):estimate_affine(a,b)
