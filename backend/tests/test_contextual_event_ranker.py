"""Small synthetic fixtures for the contextual event-selection research."""
import numpy as np
import pytest
from benchmarks.compare_gp import optimal_pair
from benchmarks.metal_training.contextual_event_ranker import context_features, count_matches, decode, labels


def note(start, pitch=52):
    return {'start':start,'end':start+.1,'pitch':pitch}


def row(pool, kinds, reference=()):
    return {'pool':pool,'kind':np.array(kinds,dtype=np.int8),'X':np.arange(len(pool)*187,dtype=np.float32).reshape(-1,187)/200,
            'ref':list(reference),'v1':[n for n,k in zip(pool,kinds) if k]}


def test_context_shape_empty_and_nonempty_and_finite():
    assert context_features(row([],[])).shape==(0,319)
    r=row([note(0),note(.04,64),note(.09)], [1,0,1])
    features=context_features(r)
    assert features.shape==(3,319)
    assert np.isfinite(features).all()
    assert np.array_equal(features[:,:187],r['X'])


def test_context_does_not_depend_on_labels_or_absolute_time():
    r=row([note(1),note(1.02,64),note(1.13)], [1,0,1])
    a=context_features(r)
    r['ref']=[note(99,99)];r['artist']='irrelevant';r['condition']='irrelevant'
    r['pool']=[dict(n,start=n['start']+5,end=n['end']+5) for n in r['pool']]
    np.testing.assert_allclose(a,context_features(r),atol=1e-6)


def test_match_cardinality_and_training_targets():
    r=row([note(.04),note(.10)],[1,1],[note(0),note(.06)])
    assert count_matches(r['ref'],r['pool'])==2
    assert labels(r).tolist()==[1,1]
    rng=np.random.default_rng(12)
    for _ in range(100):
        a=[note(float(t),int(p)) for t,p in zip(rng.uniform(0,1,20),rng.integers(50,53,20))]
        b=[note(float(t),int(p)) for t,p in zip(rng.uniform(0,1,20),rng.integers(50,53,20))]
        assert count_matches(a,b)==len(list(optimal_pair(a,b)))


def test_preserve_is_identity_and_supports_chords():
    r=row([note(0),note(.01),note(.01,55)],[1,1,0])
    assert decode(r,[.2,.3,.9],0,1.1)==r['v1']
    assert len(decode(r,[.2,.3,.9],0,.8))==3


def test_weighted_schedule_beats_greedy_when_neighbor_conflicts():
    r=row([note(0),note(.025),note(.05),note(.025,55)],[0,0,0,0])
    actual=decode(r,np.array([.75,.95,.75,.9]),0,.2,mode='schedule')
    assert actual==[r['pool'][0],r['pool'][3],r['pool'][2]]


def test_schedule_does_not_select_below_threshold():
    r=row([note(0),note(.1)],[1,0])
    assert not decode(r,[.1,.2],.3,.4,mode='schedule')


def test_robust_preserve_keeps_anchor_and_allows_nonoverlapping_candidates():
    r=row([note(.1),note(.15),note(.1,55)],[1,1,1]);r['robust']=[note(.11),note(.3,64)]
    assert decode(r,[.3,.8,.9],0,1.1,mode='robust-preserve')==r['robust']
    assert decode(r,[.3,.8,.9],0,.7,mode='robust-preserve')==[r['pool'][2],r['robust'][0],r['pool'][1],r['robust'][1]]


def test_p1_group_exclusion():
    from benchmarks.metal_training.contextual_event_ranker import p1_group
    assert p1_group('p1_chords_set1_dim')
    assert p1_group('guitar-techs-P1-03')
    assert not p1_group('guitar-techs-p3-02')
    assert not p1_group('p2_chords_set1_7')


def test_adaptive_selector_does_not_consult_reference():
    from benchmarks.metal_training.contextual_event_ranker import adaptive_profile
    r=row([note(.1),note(.15),note(.1,55)],[1,1,1]);r['robust']=[r['pool'][0],r['pool'][2]];r['verified_candidates']=[r['pool'][1]]
    p=np.array([.92,.1,.91]);a=adaptive_profile(r,p,8.,.01)
    r['ref']=[note(20,99)];r['artist']='ignored'
    assert adaptive_profile(r,p,8.,.01)==a
    assert a==r['robust']


def test_p1_reserved_cache_is_not_opened_for_new_protocol(tmp_path):
    import json
    from benchmarks.metal_training.contextual_event_ranker import read_split
    new=tmp_path/'expanded-pairs-v2'/'event-verifier';new.mkdir(parents=True)
    real=tmp_path/'expanded';real.mkdir()
    (real/'real-manifest-calibrated.json').write_text(json.dumps({'development':{'artist':'fake','split':'train'}}))
    (new.parent/'manifest.json').write_text(json.dumps({'splits':{'test':[{'groups':['p1_chords_a','p2_chords_b']},{'groups':['p2_chords_a','p3-other']}]}}))
    (new/'test-000-observed.json').write_text('must not read this')
    path=new/'test-001-observed.json';path.write_text(json.dumps({'tag':'allowed','ref':[],'pool':[]}))
    np.savez(path.with_suffix('.npz'),X=np.zeros((0,187),np.float32),kind=np.empty(0,np.int8))
    assert [r['tag'] for r in read_split(tmp_path,'test',exclude_p1=True)]==['allowed']
