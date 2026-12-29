"""Synthetic single-pitch fixtures; no musical source data required."""
import numpy as np
from benchmarks.metal_training.p1_technique_pairs import SR, track


def test_technical_clip_preserves_source_pitch_and_relative_timing():
    sample=np.zeros(SR//2,dtype=np.float32);sample[round(.07*SR):round(.2*SR)]=.5
    bank={'PalmMute':[dict(sample=sample,pitch=52,offset=.07,duration=.13,source_index=3)]}
    out,notes=track(bank,np.random.default_rng(42),3.,'PalmMute',-.5)
    assert out.shape==(3*SR,2)
    assert len(notes)>5
    assert all(n['pitch']==52 and n['source_index']==3 and n['attack_observed'] for n in notes)
    assert all(0<=n['start']<n['end']<=3 for n in notes)
    assert all(a['end']<=b['start'] for a,b in zip(notes,notes[1:]))
    assert np.max(np.abs(out))<=1.
    for n in notes:
        idx=round(n['start']*SR)
        assert np.max(np.abs(out[idx:idx+round(.015*SR)]))>.1


def test_backing_uses_train_partition_and_preserves_pcm(tmp_path):
    import json
    import soundfile as sf
    from benchmarks.metal_training.p1_technique_pairs import generate_backed
    source=tmp_path/'source';original=source/'000';original.mkdir(parents=True)
    expanded=tmp_path/'expanded';train=expanded/'train'/'000';train.mkdir(parents=True)
    audio=np.full((10*SR,2),.1,dtype=np.float32)
    sf.write(original/'target.wav',audio,SR);sf.write(train/'backing.wav',audio*.2,SR)
    (original/'reference.json').write_text(json.dumps({'tracks':[],'split':'train'}))
    (source/'manifest.json').write_text(json.dumps({'performer':'guitar-techs-p1','source_sha256':'test','clips':[{'path':'000','groups':['guitar-techs-p1']}]}))
    (expanded/'manifest.json').write_text(json.dumps({'splits':{'train':[{'path':'train/000','duration':10.,'backing_group':'training-source'}],'test':[{'path':'never-read','duration':100.,'backing_group':'holdout'}]}}))
    out=tmp_path/'out';generate_backed(source,expanded,out,1)
    read=lambda file:sf.read(out/'000'/file,dtype='int16')[0].astype(np.int32)
    assert np.array_equal(read('mix.wav'),read('target.wav')+read('backing.wav'))
    assert json.loads((out/'000'/'reference.json').read_text())['backing_group']=='training-source'
