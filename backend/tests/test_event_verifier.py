import numpy as np
from backend.riffly.event_verifier import probability, bundle, predict, FEATURE_COUNT


def test_portable_tree_inference_and_missing_bundle(tmp_path):
    model={"bias":0., "trees":[[[0.,0,.5,1,2,0,1],[-1.,0,0.,0,0,1,0],[1.,0,0.,0,0,1,0]]]}
    x=np.zeros((3, FEATURE_COUNT),np.float32)
    x[:,0]=[0.,1.,np.nan]
    assert np.allclose(probability(model,x),[.26894142,.73105858,.26894142])
    assert bundle(tmp_path) is None


def test_verifier_selection_preserves_out_of_range_events_and_deduplicates():
    n=lambda p,t: {"pitch":p,"start":t,"end":t+.05}
    original=[n(24,0),n(52,.1)]
    row={"base": original,"pool":[n(52,.1),n(52,.12),n(55,.2)],"kind":np.array([1,0,0])}
    actual=predict(row,np.array([.9,.8,.2]),(.15,.35))
    assert actual==original
