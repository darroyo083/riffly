import json,hashlib
from pathlib import Path
import numpy as np
from backend.riffly.metal_adapter import bundle, merge_evidence
from backend.riffly.local_transcription import model_report

def note(p,t,confidence=1):return {'pitch':p,'start':t,'end':t+.15,'confidence':confidence}

def test_frozen_policy_preserves_original_and_adds_supported_event():
    p=np.zeros((2,150,64),dtype=np.float32)
    p[:,10:26,40-28]=.9;p[:,60:76,45-28]=.9
    base=[note(40,.12),note(41,.35)];alternative=[note(40,.12),note(45,.62)]
    result,rep=merge_evidence(base,alternative,p)
    assert [n['pitch'] for n in result]==[40,45]
    assert rep=={'removed':1,'added':1}
    assert [n['pitch'] for n in base]==[40,41]


def test_bundle_requires_correct_hash_and_parameters(tmp_path):
    weights=tmp_path/'metal-adapter-v1.pt';weights.write_bytes(b'local checkpoint bytes')
    config=tmp_path/'metal-adapter-v1.json';d={'version':1,'channels':368,'weights_sha256':hashlib.sha256(weights.read_bytes()).hexdigest(),'threshold':.45,'active':.5,'prune':.25,'add':.65}
    config.write_text(json.dumps(d));assert bundle(tmp_path)[0]==weights
    weights.write_bytes(b'bad');assert bundle(tmp_path) is None
    weights.write_bytes(b'local checkpoint bytes');d['prune']=.9;config.write_text(json.dumps(d));assert bundle(tmp_path) is None


def test_metal_reporting_keeps_fallback_clear():
    label,warning=model_report({'metal_report':{'added':4,'removed':2},'used_tabcnn':True},'')
    assert 'Adaptador metal' in label and '4' in warning
    label,warning=model_report({'metal_error':True},'')
    assert 'Adaptador metal' not in label and 'Dettato' in warning

def test_tta_restores_transposition_and_time():
    from backend.riffly.metal_adapter import restore_view,STEP
    # A two-semitone shift and 2x rate: detected at frame 10, original frame 20.
    p=np.zeros((2,50,64),np.float32);p[:,10,42-28]=1
    q=restore_view(p,2,2,100)
    assert np.argmax(q[0,:,40-28])==20
    assert q[0,20,40-28]==1
    assert q[0,20,42-28]==0

def test_tta_does_not_penalize_unsupported_edge_pitches():
    from backend.riffly.metal_adapter import average_views
    p=np.ones((2,4,64),np.float32)*.8
    a=np.ones_like(p)*.4;a[:,:,-5:]=0
    q=average_views(p,[(5,a)])
    assert np.allclose(q[:,:,:-5],.6)
    assert np.allclose(q[:,:,-5:],.8)

def test_v2_bundle_validates_new_policy_and_falls_back_to_v1(tmp_path):
    weights=tmp_path/'metal-adapter-v1.pt';weights.write_bytes(b'local')
    sha=hashlib.sha256(weights.read_bytes()).hexdigest()
    d={'version':1,'channels':368,'weights_sha256':sha,'threshold':.45,'active':.5,'prune':.25,'add':.65}
    (tmp_path/'metal-adapter-v1.json').write_text(json.dumps(d))
    v2=dict(d,version=2,shifts=[-5,-2,2,5],threshold=.25,active=.4,prune=.55,add=.35)
    target=tmp_path/'metal-adapter-v2.json';target.write_text(json.dumps(v2))
    assert bundle(tmp_path)[1]['version']==2
    v2['shifts']=[-8];target.write_text(json.dumps(v2))
    assert bundle(tmp_path)[1]['version']==1

def test_v2_model_report():
    label,warning=model_report({'metal_report':{'version':2,'added':4,'removed':2}},'')
    assert 'v2' in label and '4' in warning


def test_robust_bundle_is_explicit_and_never_replaces_standard(tmp_path):
    weights = tmp_path / 'metal-adapter-robust.pt'
    weights.write_bytes(b'robust checkpoint fixture')
    config = tmp_path / 'metal-adapter-robust.json'
    d = dict(version=3, variant='robust', channels=368,
             weights_sha256=hashlib.sha256(weights.read_bytes()).hexdigest(),
             threshold=.25, active=.5, prune=.4, add=.45)
    config.write_text(json.dumps(d))
    assert bundle(tmp_path) is None
    assert bundle(tmp_path, 'robust')[0] == weights
    assert bundle(tmp_path, 'unknown') is None
    label, warning = model_report({'metal_report': {'version': 3, 'variant': 'robust', 'added': 2, 'removed': 1}}, '')
    assert 'robusto' in label and '2' in warning
    d['variant'] = 'standard'
    config.write_text(json.dumps(d))
    assert bundle(tmp_path, 'robust') is None
