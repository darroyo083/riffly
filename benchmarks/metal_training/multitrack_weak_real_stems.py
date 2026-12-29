"""Prepare aligned, independently recorded guitar stems for weak supervision.

Uses one existing local band's multitrack only (the predeclared TRAIN
accompaniment group in the expanded corpus). No MIDI/reference is invented:
the output deliberately contains no notes or score. Individual stems and
their aligned local accompaniment supply privileged acoustic teacher inputs.
"""
from pathlib import Path
import json,math
from fractions import Fraction
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly
from pitchnet import WORK,DATA,SR
D=WORK/'expanded-pairs-v2';OUT=D/'weak-real-stems';SEED=52119

def read(path):
    x,sr=sf.read(path,dtype='float32',always_2d=True)
    if sr!=SR:
        f=Fraction(SR,sr);x=resample_poly(x,f.numerator,f.denominator,axis=0).astype(np.float32)
    if x.shape[1]==1:x=np.repeat(x,2,axis=1)
    return x

def level(x):return float(np.sqrt(np.mean(x*x)))

def main():
    OUT.mkdir(exist_ok=True)
    manifest=json.loads((D/'manifest.json').read_text())
    train_groups={r['backing_group'] for r in manifest['splits']['train']}
    test_groups={r['backing_group'] for r in manifest['splits']['test']}
    assert len(train_groups)==1 and not train_groups&test_groups
    folder=next(p for p in (DATA/'sources/raw').iterdir() if p.name in train_groups)
    guitars=sorted(folder.glob('*ElecGtr*.wav'))
    assert len(guitars)>=2
    # The local multitrack includes shortened takes; their absolute start is
    # not verified. Keep only the full-length guitar recordings.
    longest=max(sf.info(p).duration for p in guitars)
    guitars=[p for p in guitars if sf.info(p).duration>=.97*longest]
    assert len(guitars)>=2
    gs=[read(p) for p in guitars]
    bg=[read(next(folder.glob(pattern))) for pattern in ('*BassDI*.wav','*Overheads*.wav','*LeadVox1*.wav')]
    N=12*SR;length=min(len(x) for x in gs+bg)
    rng=np.random.default_rng(SEED);plan=[];levels=[level(x) for x in gs]
    # Distinct windows from the same performer/session. Energy criteria only;
    # never choose using reference tabs or transcription scores.
    for a in range(0,length-N,5*SR):
        active=[i for i,x in enumerate(gs) if level(x[a:a+N])>.12*max(1e-6,levels[i])]
        for i in active:
            for j in active:
                if i<j:plan.append((a,i,j))
    rng.shuffle(plan);selected=[];times=set()
    for a,i,j in plan:
        if a in times:continue
        times.add(a);selected.append((a,i,j))
        if len(selected)>=20:break
    assert len(selected)>=10
    result=[]
    for k,(a,i,j) in enumerate(selected):
        p=OUT/f'{k:03}';p.mkdir(exist_ok=True)
        x,y=[gs[i][a:a+N],gs[j][a:a+N]];bed=sum(b[a:a+N] for b in bg)
        peak=max(float(np.abs(v).max()) for v in (x,y,bed,x+y,x+y+bed))
        scale=min(1.,.92/max(1e-6,peak))
        x,y,b=[np.rint(v*scale*32767).astype(np.int32) for v in (x,y,bed)]
        for name,v in [('guitar1',x),('guitar2',y),('target',x+y),('backing',b),('mix',x+y+b)]:
            assert abs(v).max()<32768
            sf.write(p/(name+'.wav'),v.astype(np.int16),SR,subtype='PCM_16')
        result.append({'path':p.name,'source_group':folder.name,'offset_samples':a,'target_tracks':[guitars[i].name,guitars[j].name],'duration':12.,'label_scope':'unlabelled; acoustic teacher only'})
    (OUT/'manifest.json').write_text(json.dumps(result,indent=2))
    print('weak real aligned excerpts',len(result),'distinct physical guitar tracks',len(set(g for r in result for g in r['target_tracks'])),flush=True)

if __name__=='__main__':main()
