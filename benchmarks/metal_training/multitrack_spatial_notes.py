"""Evaluate exact stable Dettato and optional stereo parts on new local pairs.
Old spatial directions are always preferred; fallback is tested only when the
original solver abstains. Compare note unions and per-guitar reference F1.
"""
import json,time
from pathlib import Path
from collections import defaultdict
import numpy as np
import soundfile as sf
import torch
from dettato import Dettato
from riffly.metal_adapter import merge_evidence,decode
from riffly.providers import pitch_range
from multitrack_spatial import histograms,robust,old,sisdr
from expanded_capture import pair
from multitrack_teacher import reference
D=Path('/work/real-two-guitars');OUT=D/'spatial-notes';P=D/'teacher'/'cells'

def detect(engine,x,sr,duration):
    z=engine.transcribe(x.astype(np.float32),rate=sr);return [{'pitch':int(p),'start':float(a),'end':min(duration,float(b))} for tr in z.tracks if not tr.is_drum for a,b,p,_ in tr.notes if int(p) in pitch_range('guitar') and 0<=a<min(b,duration)]

def union(parts):
    by=defaultdict(list);out=[]
    for i,ns in enumerate(parts):
        for n in ns:
            cand=by[n['pitch']];found=next((x for x in cand if i not in x['tracks'] and abs(n['start']-x['start'])<=.020),None)
            if found:found['tracks'].add(i);found['end']=max(found['end'],n['end'])
            else:
                x=dict(n,tracks={i});out.append(x);cand.append(x)
    return out

def metric(ref,ns,d):
    ref=[n for n in ref if .25<=n['start']<d-.10];ns=[n for n in ns if .25<=n['start']<d-.10];h=len(pair(ref,ns,.05));return 2*h/max(1,len(ref)+len(ns))

def main():
    torch.set_num_threads(2);engine=Dettato.from_pretrained('cuda');m=json.loads((D/'manifest.json').read_text());th=json.loads((D/'spatial-metrics.json').read_text())['policy'];teacher_policy=json.loads((D/'teacher/frozen.json').read_text())['policy'];OUT.mkdir(exist_ok=True);results={}
    for i,r in enumerate(m['splits']['test']):
        p=D/r['path'];f=OUT/f'{i:03d}.json'
        if f.exists():results[r['path']]=json.loads(f.read_text());continue
        x,sr=sf.read(p/'mix.wav',dtype='float32');d=len(x)/sr;ref,z=reference(p);parts=[[n for n in t['notes'] if n['attack_observed']] for t in z['tracks']];raw=detect(engine,x.mean(1),sr,d);pv=np.load(P/f'test-{i:03d}-v1.npy').astype(np.float32);pt=np.load(P/f'test-{i:03d}-teacher.npy').astype(np.float32);v,_=merge_evidence(raw,decode(pv,d,.45,.5),pv,.25,.65);a,b,c,e=teacher_policy;teach,_=merge_evidence(raw,decode(pt,d,a,b),pt,c,e)
        oo=old(x,sr);nn=oo if oo is not None else robust(histograms(x,sr),th);score={k:metric(ref,z,d) for k,z in [('stable',raw),('v1',v),('teacher',teach)]};score.update(existing_accepted=bool(oo is not None),new_accepted=bool(nn is not None),existing_union=score['stable'],new_union=score['stable'])
        if nn is not None:
            y=np.linalg.solve(np.stack([1-nn,1+nn]),x.T);ns=[detect(engine,g,sr,d) for g in y];s=metric(ref,union(ns),d);score['new_union']=s;score['per_guitar']=max((metric(parts[0],ns[0],d)+metric(parts[1],ns[1],d))/2,(metric(parts[0],ns[1],d)+metric(parts[1],ns[0],d))/2)
            if oo is not None:score['existing_union']=s
        f.write_text(json.dumps(score));results[r['path']]=score;print('spatial notes',r['path'],{k:round(v*100,2) if isinstance(v,float) else v for k,v in score.items()},flush=True)
    (OUT/'results.json').write_text(json.dumps(results,indent=2));print('FULL RANGE NOTE MACRO',{k:round(float(np.mean([r[k] for r in results.values()]))*100,2) for k in ['stable','v1','teacher','existing_union','new_union']},flush=True)
if __name__=='__main__':main()
