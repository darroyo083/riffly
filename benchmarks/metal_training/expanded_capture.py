"""Capture real audio evidence for an event verifier and direct residual adaptation.

All sources are supplied locally. Reference notes are only used for training or
evaluation inside predeclared aligned regions. Inference uses raw audio events,
pretrained hidden activations and their probability context. No reference is
used for generating candidates.
"""
import json,math,sys,time
from pathlib import Path
from bisect import bisect_left,bisect_right
from collections import defaultdict
import numpy as np
import torch
from dettato.transcriber import Transcriber
from dettato.transcriber.frontend import PITCH_LO,N_KEYS
from transfer import Adapter,capture,labels,sample_cells
from pitchnet import WORK,DATA,SR,STEP,LOW,HIGH,decode
from tta import input_clip
from riffly.metal_adapter import merge_evidence,support
OUT=WORK/'expanded';WIN=12.;PAD=1.2

def pair(ref,actual,tol=.05):
    by=defaultdict(list)
    for j,n in enumerate(actual):by[n['pitch']].append((n['start'],j))
    for group in by.values():group.sort()
    candidates=[]
    for i,n in enumerate(ref):
        group=by[n['pitch']];t=n['start'];a=bisect_left(group,(t-tol,-1));b=bisect_right(group,(t+tol,len(actual)))
        candidates.extend((abs(t-s),i,j) for s,j in group[a:b])
    used=set();found=set();o=[]
    for _,i,j in sorted(candidates):
        if i not in found and j not in used:found.add(i);used.add(j);o.append((i,j))
    return o

def pack(b,z,hop,length):
    p=torch.sigmoid(torch.from_numpy(z.astype(np.float32))).numpy().transpose(2,0,1)[:,:,LOW-PITCH_LO:HIGH-PITCH_LO+1]
    if abs(hop-STEP)>.0001:
        old=np.arange(p.shape[1])*hop;new=np.arange(max(1,math.ceil(length/STEP)))*STEP
        p=np.stack([np.stack([np.interp(new,old,ch[:,i]) for i in range(ch.shape[1])],1) for ch in p]).astype(np.float32)
    return p

def infer_window(engine,head,x,device):
    h,b=capture(engine,x);shape=b.shape;xx=h.reshape(-1,h.shape[-1]);bb=b.reshape(-1,2);out=[]
    for i in range(0,len(xx),16000):
        z=slice(i,i+16000)
        with torch.no_grad():logits,_=head(torch.from_numpy(xx[z]).to(device).float(),torch.from_numpy(bb[z]).to(device).float())
        out.append(logits.cpu().numpy())
    z=np.concatenate(out).reshape(shape)
    return h,b,z,pack(b,b,engine.hop,len(x)/SR),pack(b,z,engine.hop,len(x)/SR)

def union(base,p,q,duration):
    pool=[dict(n) for n in base];kind=[1]*len(base)
    by=defaultdict(list)
    for n in base:by[n['pitch']].append(n['start'])
    for a in by.values():a.sort()
    cand=decode(p,duration,.13,.22)+decode(q,duration,.13,.22)
    for n in sorted(cand,key=lambda n:-n['confidence']):
        t=n['start'];ts=by[n['pitch']]
        if bisect_right(ts,t+.036)>bisect_left(ts,t-.036):continue
        if n['end']-t<.025:continue
        pool.append(n);kind.append(0);ts.append(t);ts.sort()
    return pool,np.array(kind,np.int8)

OFFSETS=(-8,-4,-2,0,2,4,8,16)
PITCH_OFF=(-24,-19,-12,-7,-5,-1,1,5,7,12,19,24)

def event_features(notes,kind,h,b,z,p,q,hop,register):
    T,P=h.shape[:2];W=h.shape[-1]
    base_times=defaultdict(list)
    for n,k in zip(notes,kind):
        if k:base_times[n['pitch']].append(n['start'])
    for ts in base_times.values():ts.sort()
    allt=sorted(n['start'] for n,k in zip(notes,kind) if k)
    out=[]
    for n,k in zip(notes,kind):
        t=n['start'];pitch=int(n['pitch']);i=int(round(t/hop));j=pitch-PITCH_LO;dur=max(.001,n['end']-t)
        if not (0<=i<T and 0<=j<P):
            out.append(np.zeros(W*2+4+4*len(OFFSETS)+4*len(PITCH_OFF)+12,np.float32));continue
        a=max(0,i-3);e=min(T,i+4);peak=a+int(np.argmax(z[a:e,j,0]))
        h0=h[max(0,peak-1):min(T,peak+2),j,:].astype(np.float32).mean(0)
        hprev=h[max(0,peak-6):max(1,peak-2),j,:].astype(np.float32).mean(0)
        if not np.all(np.isfinite(hprev)):hprev=h0
        feature=[h0,h0-hprev,np.array([float(k),(pitch-register)/64,min(dur,2),np.log1p(dur*20)],np.float32)]
        for dt in OFFSETS:
            ix=int(np.clip(peak+dt,0,T-1));feature.append(np.concatenate([b[ix,j],z[ix,j]])/6)
        for dp in PITCH_OFF:
            jx=j+dp
            if 0<=jx<P:feature.append(np.concatenate([b[a:e,jx].max(0),z[a:e,jx].max(0)])/6)
            else:feature.append(np.full(4,-1.5,np.float32))
        o,f=support(p,n);u,v=support(q,n);same=base_times[pitch]
        ix=bisect_left(same,t-.015);jx=bisect_right(same,t+.015)
        prev=min(1.,t-same[ix-1]) if ix else 1.;nxt=min(1.,same[jx]-t) if jx<len(same) else 1.
        chord=bisect_right(allt,t+.045)-bisect_left(allt,t-.045)
        broad=bisect_right(allt,t+.25)-bisect_left(allt,t-.25)
        glob=z[i,:,0];feature.append(np.array([o,f,u,v,prev,nxt,chord/8,broad/32,(peak-i)/4.,(glob>0).mean(),float(glob.max())/6,float(glob[j])/6],np.float32))
        out.append(np.concatenate(feature))
    return np.array(out,np.float16).reshape(-1,W*2+4+4*len(OFFSETS)+4*len(PITCH_OFF)+12)

def add_offset(notes,offset):
    return [dict(n,start=n['start']+offset,end=n['end']+offset) for n in notes]

def chunks(x,raw,engine,head,device,regions):
    duration=len(x)/SR;register=float(np.quantile([n['pitch'] for n in raw],.1))
    candidates=[];kinds=[];features=[];v1=[];views=[];sample_sets=[]
    for r in regions:
        lo,hi=r['start'],min(r['end'],duration);ref=r['reference']
        for k,start in enumerate(np.arange(lo,hi,WIN)):
            end=min(hi,start+WIN);a=max(0,start-PAD);b=min(duration,end+PAD);a=round(a*SR)/SR;b=round(b*SR)/SR
            seg=x[round(a*SR):round(b*SR)]
            h,base,adapted,p,q=infer_window(engine,head,seg,device)
            local=[dict(n,start=n['start']-a,end=n['end']-a) for n in raw if a<=n['start']<b and LOW<=n['pitch']<=HIGH]
            pool,kind=union(local,p,q,len(seg)/SR);m=event_features(pool,kind,h,base,adapted,p,q,engine.hop,register)
            ids=np.array([start<=n['start']+a<end for n in pool],dtype=bool)
            candidates.extend(add_offset([n for n,ok in zip(pool,ids) if ok],a));kinds.extend(kind[ids].tolist());features.append(m[ids])
            fused,_=merge_evidence(local,decode(q,len(seg)/SR,.45,.5),q,.25,.65);v1.extend(add_offset([n for n in fused if start<=n['start']+a<end],a))
            if r.get('training'):
                # Train only on aligned user-provided material; use soft
                # onset target on a short timing neighborhood.
                rr=[dict(n,start=n['start']-a,end=n['end']-a) for n in ref if a<=n['start']<b]
                yy=labels(rr,h.shape[0],engine.hop)
                xx,bb,yy=sample_cells(h,base,yy,np.random.default_rng(8143+k),max_cells=4000)
                sample_sets.append((xx,bb,yy))
    # Preserve out-of-range baseline notes; these aren't corrected by the model.
    for n in raw:
        if not LOW<=n['pitch']<=HIGH and any(r['start']<=n['start']<r['end'] for r in regions):
            v1.append(n)
    return candidates,np.array(kinds,np.int8),np.concatenate(features),v1,sample_sets

def main():
    torch.set_num_threads(3);device=torch.device('cuda');engine=Transcriber.from_pretrained('cuda')
    head=Adapter(engine.channels).to(device);head.load_state_dict(torch.load(WORK/'transfer-head.pt',weights_only=True,map_location=device));head.eval()
    manifest=json.loads((OUT/'real-manifest.json').read_text(encoding='utf8'));started=time.monotonic()
    for name,row in manifest.items():
        path=OUT/f'{name}-events.npz';info=OUT/f'{name}-events.json'
        if path.exists() and info.exists():continue
        x=input_clip(DATA/'multi-metal'/f'{name}.stem.wav');raw=json.loads((DATA/'multi-metal'/f'{name}.raw.json').read_text(encoding='utf-8-sig'))
        regions=[dict(r,training=row['split'] in ('train','validation')) for r in row['regions']]
        pool,k,features,v1,samples=chunks(x,raw,engine,head,device,regions);ref=[n for r in regions for n in r['reference']]
        y=np.zeros(len(pool),np.float32)
        for i,j in pair(ref,pool):y[j]=1
        np.savez(path,x=features,k=k,y=y)
        info.write_text(json.dumps({'pool':pool,'prior':v1,'raw':[n for n in raw if any(r['start']<=n['start']<r['end'] for r in regions)],'reference':ref,'artist':row['artist'],'split':row['split']}),encoding='utf8')
        if samples:
            np.savez(OUT/f'{name}-cells.npz',x=np.concatenate([s[0] for s in samples]),b=np.concatenate([s[1] for s in samples]),y=np.concatenate([s[2] for s in samples]))
        print('expanded',name,row['split'],'candidates',len(pool),'positive',int(y.sum()),'reference',len(ref),'seconds',round(time.monotonic()-started,1),flush=True)
if __name__=='__main__':main()
