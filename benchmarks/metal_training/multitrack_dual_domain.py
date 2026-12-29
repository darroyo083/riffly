"""Select a teacher policy jointly on reserved controlled validation mixtures
and the real validation artist; diagnostic test songs are not used in choice.
"""
import json
from pathlib import Path
import numpy as np
import torch
from dettato.transcriber import Transcriber
from transfer import Adapter
from expanded_head import model_maps
from tta import input_clip
from pitchnet import WORK,DATA,decode,STEP,SR
from riffly.metal_adapter import merge_evidence
from expanded_capture import pair
from multitrack_teacher import metric as controlled_metric
D=WORK/'real-two-guitars'/'teacher';E=WORK/'expanded';OUT=D/'dual-domain';OUT.mkdir(exist_ok=True)
def main():
    torch.set_num_threads(3);device=torch.device('cuda');engine=Transcriber.from_pretrained('cuda');head=Adapter(engine.channels).to(device);head.load_state_dict(torch.load(D/'teacher-head.pt',weights_only=True,map_location=device));head.eval();manifest=json.loads((E/'real-manifest-calibrated.json').read_text());m=json.loads((D.parent/'manifest.json').read_text());val=[]
    def real_metric(r,notes):
        h=len(pair(r['reference'],notes));return {'hits':h,'f1':2*h/max(1,len(notes)+len(r['reference']))}
    if (OUT/'frozen.json').exists():
        cfg=json.loads((OUT/'frozen.json').read_text());policy=cfg['policy'];print('using frozen policy',policy,flush=True)
    else:
        for i,r in enumerate(m['splits']['validation']):
            tag=f'validation-{i:03d}';d=json.loads((D/'cells'/f'{tag}.json').read_text());p=np.load(D/'cells'/f'{tag}-teacher.npy').astype(np.float32);q=np.load(D/'cells'/f'{tag}-v1.npy').astype(np.float32);prior,_=merge_evidence(d['raw'],decode(q,d['duration'],.45,.5),q,.25,.65);val.append((d,p,prior))
        name=next(n for n,v in manifest.items() if v['split']=='validation');meta=manifest[name];d=json.loads((E/'mix-verifier'/f'{name}-events.json').read_text());raw=json.loads((DATA/'multi-metal'/f'{name}.raw.json').read_text());p=model_maps(engine,head,input_clip(DATA/'multi-metal'/f'{name}.stem.wav'),device);inside=lambda n:any(z['start']<=n['start']<z['end'] for z in meta['regions']);dur=p.shape[1]*STEP
        def real_metric(r,notes):
            h=len(pair(r['reference'],notes));return {'hits':h,'f1':2*h/max(1,len(notes)+len(r['reference']))}
        base_real=real_metric(d,d['prior']);base_val=[controlled_metric(r,prior) for r,q,prior in val];rank=[]
        for a,b in [(a,b) for a in (.25,.35,.45,.55,.65) for b in (.30,.40,.50,.60)]:
            ra=decode(p,dur,a,b);ca=[decode(q,r['duration'],a,b) for r,q,prior in val]
            for pr,add in [(a,b) for a in (.0,.10,.20,.25,.30,.40) for b in (.45,.55,.65,.75,.85,.95,1.1)]:
                rn=real_metric(d,[n for n in merge_evidence(raw,ra,p,pr,add)[0] if inside(n)]);ms=[controlled_metric(r,merge_evidence(r['raw'],alt,q,pr,add)[0]) for (r,q,prior),alt in zip(val,ca)]
                if rn['hits']<.98*base_real['hits'] or sum(z['hits'] for z in ms)<.98*sum(z['hits'] for z in base_val):continue
                v=float(np.mean([z['f1'] for z in ms]));score=.6*rn['f1']+.4*v;rank.append((score,(a,b,pr,add),rn['f1'],v))
        cfg=max(rank,key=lambda z:z[0]) if rank else (0.,(.45,.5,.25,.65),0.,0.);frozen={'score':cfg[0],'policy':cfg[1],'real_validation':cfg[2],'controlled_validation':cfg[3]};(OUT/'frozen.json').write_text(json.dumps(frozen,indent=2));print('DUAL DOMAIN FROZEN',frozen,flush=True);policy=cfg[1]
    result={}
    for n,r in manifest.items():
        if r['split']!='test':continue
        d2=json.loads((E/'mix-verifier'/f'{n}-events.json').read_text());x=input_clip(DATA/'multi-metal'/f'{n}.stem.wav');p2=model_maps(engine,head,x,device);raw2=json.loads((DATA/'multi-metal'/f'{n}.raw.json').read_text());a,b,pr,add=policy;out,_=merge_evidence(raw2,decode(p2,len(x)/SR,a,b),p2,pr,add);out=[n for n in out if any(t['start']<=n['start']<t['end'] for t in r['regions'])];z={k:real_metric(d2,ns)['f1'] for k,ns in [('stable',d2['raw']),('v1',d2['prior']),('dual_teacher',out)]};result[n]=z;print('dual real',n,{k:round(v*100,2) for k,v in z.items()},flush=True)
    cv=[]
    for i,r in enumerate(m['splits']['test']):
        tag=f'test-{i:03d}';d2=json.loads((D/'cells'/f'{tag}.json').read_text());q=np.load(D/'cells'/f'{tag}-teacher.npy').astype(np.float32);a,b,pr,add=policy;cv.append(controlled_metric(d2,merge_evidence(d2['raw'],decode(q,d2['duration'],a,b),q,pr,add)[0])['f1'])
    result['controlled_test_macro']=float(np.mean(cv));print('DUAL CONTROLLED',round(result['controlled_test_macro']*100,2),flush=True);(OUT/'test.json').write_text(json.dumps(result,indent=2))
if __name__=='__main__':main()
