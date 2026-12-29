"""Use privileged real isolated guitar stems as uncertain acoustic teachers.

No fabricated reference score. Positives need concordant onset and frame
evidence from both frozen heads on at least one original isolated guitar.
Negatives require both original guitar stems to have low evidence. All other
events are ignored. The student sees the production-separated full mix.
"""
import json,gc
from pathlib import Path
import numpy as np
import torch
from dettato import Dettato
from riffly.isolation_engine import load_engine,run_engine
from riffly.metal_adapter import support
from transfer import Adapter
from tta import input_clip
from pitchnet import WORK
from multitrack_event_verifier import S, maps_both,raw_notes,create_row,save_row

D=WORK/'expanded-pairs-v2/weak-real-stems'
OUT=D/'events'

def teacher_labels(row,views):
    # For positives, agreement must be on the SAME physically separate
    # guitar. For negatives, all guitar views must lack both kinds of evidence.
    weights=[];labels=[]
    for n in row['pool']:
        per=[]
        for p,q in views:
            a,b=support(p,n);c,d=support(q,n);per.append((min(a,c),min(b,d),max(a,c),max(b,d)))
        pos=max((min(a,b) for a,b,_,_ in per),default=0.)
        neg=max((max(c,d) for _,_,c,d in per),default=1.)
        if pos>=.58:
            labels.append(1);weights.append(max(.45,min(.85,pos)))
        elif neg<=.18:
            labels.append(0);weights.append(.35)
        else:
            labels.append(0);weights.append(0.)
    return np.array(labels,np.int8),np.array(weights,np.float32)

def main():
    OUT.mkdir(exist_ok=True)
    records=json.loads((D/'manifest.json').read_text())
    # First isolate all full mixtures, releasing the separator before loading
    # the transcriber. This stays entirely outside the user's job database.
    engine=load_engine('bs-roformer-6s',Path('/app/models'),'cuda',3)
    for row in records:
        p=D/row['path'];out=p/'isolated'
        if not (out/'guitar.wav').is_file():run_engine(engine,p/'mix.wav',out,('guitar',),lambda *_:None)
    del engine;gc.collect();torch.cuda.empty_cache()
    torch.set_num_threads(3);device=torch.device('cuda');pipe=Dettato.from_pretrained('cuda');heads=[]
    for path in (WORK/'transfer-head.pt',S/'head.pt'):
        head=Adapter(pipe.transcriber.channels).to(device)
        head.load_state_dict(torch.load(path,weights_only=True,map_location=device));heads.append(head.eval())
    policy=json.loads((S/'frozen.json').read_text())['policy']
    for row in records:
        p=D/row['path'];dst=OUT/(row['path']+'.json')
        if dst.exists():continue
        views=[]
        for i in (1,2):
            x=input_clip(p/f'guitar{i}.wav')
            views.append(maps_both(pipe.transcriber,heads,x,device))
        src=p/'isolated/guitar.wav';x=input_clip(src);raw=raw_notes(pipe,src,row['duration'])
        a,b=maps_both(pipe.transcriber,heads,x,device);a,b=[v.astype(np.float16).astype(np.float32) for v in (a,b)]
        z=create_row(row['path'],'clean',dict(reference=[],raw=raw,duration=row['duration']),a,b,x,policy)
        labels,weights=teacher_labels(z,views);mask=weights>0
        z['X']=z['X'][mask];z['y']=labels[mask];z['kind']=z['kind'][mask];z['pool']=[n for n,ok in zip(z['pool'],mask) if ok]
        z.update(condition='weak-real',domain='weak')
        save_row(z,dst);np.save(dst.with_suffix('.weights.npy'),weights[mask])
        print('weak captured',row['path'],'certain positive',int(labels[mask].sum()),'certain negative',int(mask.sum()-labels[mask].sum()),flush=True)
if __name__=='__main__':main()
