"""Privileged isolated-stem teacher for local two-guitar mixtures.
Labels are exact because both stems and reference tracks were saved before
mixing. The deployed-style student would use only the mixture. Test source
identities never enter training, epoch selection or threshold selection.
"""
import json,time,math
from pathlib import Path
from bisect import bisect_left
from collections import defaultdict
import numpy as np
import torch
import torch.nn.functional as F
from dettato import Dettato
from dettato.transcriber.frontend import PITCH_LO,N_KEYS
from transfer import Adapter,capture,as_audio,infer
from tta import input_clip
from pitchnet import WORK,DATA,STEP,SR,LOW,HIGH,decode
from riffly.metal_adapter import merge_evidence
from expanded_capture import pair
from expanded_head import model_maps
D=WORK/'real-two-guitars';OUT=D/'teacher';SEED=82912

def reference(path):
    z=json.loads((path/'reference.json').read_text());notes=[];by=defaultdict(list)
    for i,tr in enumerate(z['tracks']):
        for n in tr['notes']:
            if not n['attack_observed']:continue
            notes.append(dict(n,track=i))
    result=[]
    for n in sorted(notes,key=lambda a:a['start']):
        v=by[n['pitch']];other=next((x for x in reversed(v) if n['start']-x['start']<=.020 and n['track'] not in x['tracks']),None)
        if other:other['tracks'].add(n['track']);other['end']=max(other['end'],n['end'])
        else:
            x=dict(n,tracks={n['track']});v.append(x);result.append(x)
    return [{k:v for k,v in n.items() if k!='tracks'} for n in result],z

def target(z,T,hop):
    y=np.zeros((T,N_KEYS,2),np.uint8)
    for tr in z['tracks']:
        for n in tr['notes']:
            p=int(n['pitch'])-PITCH_LO;a=round(n['start']/hop);b=round(n['end']/hop)
            if not 0<=p<N_KEYS or a>=T or b<0:continue
            if n['attack_observed']:y[max(0,a-1):min(T,a+2),p,0]=1
            y[max(0,a):min(T,max(a+1,b)),p,1]=1
    return y

def maps(engine,x):
    m,_=engine.run(as_audio(x),hop_frac=.5,batch=1,taps=(),buf_device='cpu');return np.stack([np.maximum(m['onset'],m['onset2']),np.maximum(m['frame'],m['frame2'])],axis=-1)

def sample(h,b,y,q,rng,hop):
    T=min(len(h),len(q));h=h[:T].reshape(-1,h.shape[-1]);b=b[:T].reshape(-1,2);y=y[:T].reshape(-1,2);q=q[:T].reshape(-1,2);mask=np.repeat((np.arange(T)*hop>=.25)&(np.arange(T)*hop<(T*hop-.10)),N_KEYS)
    def pick(cond,n):
        ids=np.flatnonzero(cond&mask);return rng.choice(ids,min(n,len(ids)),replace=False)
    ids=np.unique(np.concatenate([pick(y[:,0]>0,1300),pick((y[:,1]>0)&(y[:,0]==0),2200),pick((y[:,0]==0)&(b[:,0]>-2),2100),pick((y[:,0]==0)&(q[:,0]>.25),1400),pick((y[:,1]==0)&(b[:,1]>-1),1500),pick((y[:,1]==0)&(y[:,0]==0),1500)]));return h[ids],b[ids],y[ids],q[ids].astype(np.float16)

def raw_notes(pipeline,path,duration):
    r=pipeline.transcribe(str(path));return [{'pitch':int(p),'start':float(a),'end':min(duration,float(b))} for tr in r.tracks if not tr.is_drum for a,b,p,_ in tr.notes if 28<=p<=91 and 0<=a<min(b,duration)]

def capture_all(pipeline,m,head,device):
    engine=pipeline.transcriber;rng=np.random.default_rng(SEED);cache=OUT/'cells';cache.mkdir(exist_ok=True);start=time.monotonic()
    for split in ('train','validation','test'):
        for i,row in enumerate(m['splits'][split]):
            tag=f'{split}-{i:03d}';path=D/row['path'];f=cache/f'{tag}.npz';info=cache/f'{tag}.json';qfile=cache/f'{tag}-v1.npy'
            if f.exists() and info.exists() and qfile.exists():continue
            ref,z=reference(path);x=input_clip(path/'mix.wav');duration=z['duration'];h,b=capture(engine,x);y=target(z,h.shape[0],engine.hop)
            q=np.maximum(maps(engine,input_clip(path/'guitar1.wav')),maps(engine,input_clip(path/'guitar2.wav')));xx,bb,yy,tt=sample(h,b,y,q,rng,engine.hop);np.savez(f,x=xx,b=bb,y=yy,teacher=tt);del h,b,y,q,xx,bb,yy,tt
            # Independent exact stable pipeline and frozen Metal v1 adapter.
            if split!='train':
                raw=raw_notes(pipeline,path/'mix.wav',duration);prob=infer(engine,head,x,device);np.save(qfile,prob.astype(np.float16));oracle=raw_notes(pipeline,path/'guitar1.wav',duration)+raw_notes(pipeline,path/'guitar2.wav',duration)
                info.write_text(json.dumps({'reference':ref,'raw':raw,'oracle':oracle,'duration':duration}));
            else:
                np.save(qfile,np.zeros(1,np.float16));info.write_text(json.dumps({'reference_count':len(ref),'duration':duration}))
            if (i+1)%4==0 or i+1==len(m['splits'][split]):print('teacher capture',split,i+1,'/',len(m['splits'][split]),'seconds',round(time.monotonic()-start,1),flush=True)

def data(paths,teacher=True):
    xs=[[],[],[],[]]
    for path in paths:
        d=np.load(path);x,b,y=[d[k] for k in ('x','b','y')];q=d['teacher'] if teacher else np.full(y.shape,-1,np.float16)
        for a,v in zip(xs,(x,b,y,q)):a.append(v)
    return tuple(np.concatenate(a) for a in xs)

def train(engine,device,m):
    p=OUT/'cells';xt,bt,yt,qt=data(sorted(p.glob('train-*.npz')));xv,bv,yv,qv=data(sorted(p.glob('validation-*.npz')));real=[WORK/'expanded'/f'{n}-cells.npz' for n,r in json.loads((WORK/'expanded/real-manifest-calibrated.json').read_text()).items() if r['split']=='train'];xr,br,yr,qr=data(real,False)
    rng=np.random.default_rng(SEED);head=Adapter(engine.channels).to(device);head.load_state_dict(torch.load(WORK/'transfer-head.pt',weights_only=True));opt=torch.optim.AdamW(head.parameters(),lr=3e-4,weight_decay=.012);best=1e9
    def tensor(z,ids):return [torch.from_numpy(a[ids]).to(device).float() for a in z]
    def loss(x,b,y,q,distill=True):
        z,d=head(x,b);l=F.binary_cross_entropy_with_logits(z,y,reduction='none');base=l[:,0].mean()+.45*l[:,1].mean()+.016*d.square().mean()
        if not distill:return base
        # Trust stem teacher only where it agrees with the exact annotation.
        valid=(q>=0)&((q-y).abs()<=.35);soft=F.binary_cross_entropy_with_logits(z,q.clamp(0,1),reduction='none');return base+.20*(soft*valid).sum()/valid.sum().clamp_min(1)
    for epoch in range(14):
        head.train()
        for ids in np.array_split(rng.permutation(len(xt)),max(1,len(xt)//1024)):
            ir=rng.integers(0,len(xr),max(256,len(ids)//2));l=.7*loss(*tensor((xt,bt,yt,qt),ids))+.3*loss(*tensor((xr,br,yr,qr),ir),distill=False);opt.zero_grad(set_to_none=True);l.backward();torch.nn.utils.clip_grad_norm_(head.parameters(),2);opt.step()
        head.eval()
        with torch.no_grad():val=float(np.mean([float(loss(*tensor((xv,bv,yv,qv),i),distill=False)) for i in np.array_split(np.arange(len(xv)),max(1,len(xv)//4096))]))
        print('teacher epoch',epoch+1,'validation',round(val,5),flush=True)
        if val<best:best=val;torch.save({k:v.detach().cpu() for k,v in head.state_dict().items()},OUT/'teacher-head.pt')
    head.load_state_dict(torch.load(OUT/'teacher-head.pt',weights_only=True));head.eval();return head

def metric(r,notes):
    lo=.25;hi=r['duration']-.10;ref=[n for n in r['reference'] if lo<=n['start']<hi];notes=[n for n in notes if lo<=n['start']<hi];h=len(pair(ref,notes,.05));return {'hits':h,'reference':len(ref),'predicted':len(notes),'f1':2*h/max(1,len(ref)+len(notes))}

def make_row(engine,head,device,split,i,row):
    tag=f'{split}-{i:03d}';p=OUT/'cells';r=json.loads((p/f'{tag}.json').read_text());q=np.load(p/f'{tag}-v1.npy').astype(np.float32);f=p/f'{tag}-teacher.npy'
    if f.exists():new=np.load(f).astype(np.float32)
    else:new=infer(engine,head,input_clip(D/row['path']/'mix.wav'),device);np.save(f,new.astype(np.float16))
    prior,_=merge_evidence(r['raw'],decode(q,r['duration'],.45,.50),q,.25,.65);r['prior']=prior;return r,new

def evaluate(r,p,policy):
    th,active,pr,add=policy;return merge_evidence(r['raw'],decode(p,r['duration'],th,active),p,pr,add)[0]

def main():
    torch.manual_seed(SEED);torch.set_num_threads(3);device=torch.device('cuda');OUT.mkdir(exist_ok=True);m=json.loads((D/'manifest.json').read_text());pipeline=Dettato.from_pretrained('cuda');engine=pipeline.transcriber;base=Adapter(engine.channels).to(device);base.load_state_dict(torch.load(WORK/'transfer-head.pt',weights_only=True,map_location=device));base.eval();capture_all(pipeline,m,base,device);head=train(engine,device,m)
    val=[make_row(engine,head,device,'validation',i,r) for i,r in enumerate(m['splits']['validation'])];rank=[];baseline=[metric(r,r['prior']) for r,p in val]
    for a,b in [(a,b) for a in (.35,.45,.55,.65) for b in (.35,.45,.55)]:
        alts=[decode(p,r['duration'],a,b) for r,p in val]
        for pr,add in [(a,b) for a in (0.,.1,.2,.3,.4) for b in (.45,.55,.65,.75,.9,1.1)]:
            zz=[metric(r,merge_evidence(r['raw'],alt,p,pr,add)[0]) for (r,p),alt in zip(val,alts)]
            if sum(z['hits'] for z in zz)<.98*sum(z['hits'] for z in baseline):continue
            rank.append((float(np.mean([z['f1'] for z in zz])),(a,b,pr,add)))
    score,policy=max(rank,key=lambda z:z[0]) if rank else (0.,(.45,.5,.25,.65));frozen={'validation_f1':score,'policy':policy};(OUT/'frozen.json').write_text(json.dumps(frozen,indent=2));print('TEACHER FROZEN',frozen,flush=True)
    result={}
    for i,row in enumerate(m['splits']['test']):
        r,p=make_row(engine,head,device,'test',i,row);new=evaluate(r,p,policy);z={k:metric(r,n) for k,n in [('stable',r['raw']),('v1',r['prior']),('teacher',new),('isolated_oracle',r['oracle'])]};result[row['path']]=z;print('teacher test',row['path'],{k:round(v['f1']*100,2) for k,v in z.items()},flush=True)
    (OUT/'test.json').write_text(json.dumps(result,indent=2));print('TEACHER TEST MACRO',{k:round(float(np.mean([r[k]['f1'] for r in result.values()]))*100,2) for k in ['stable','v1','teacher','isolated_oracle']},flush=True)
    # Transfer to unchanged original artist-disjoint diagnostic recordings.
    diag={};meta=json.loads((WORK/'expanded/real-manifest-calibrated.json').read_text())
    for name,r in meta.items():
        if r['split']!='test':continue
        d=json.loads((WORK/'expanded/mix-verifier'/f'{name}-events.json').read_text());x=input_clip(DATA/'multi-metal'/f'{name}.stem.wav');p=model_maps(engine,head,x,device);allraw=json.loads((DATA/'multi-metal'/f'{name}.raw.json').read_text());now,_=merge_evidence(allraw,decode(p,len(x)/SR,policy[0],policy[1]),p,policy[2],policy[3]);inside=lambda n:any(z['start']<=n['start']<z['end'] for z in r['regions']);now=[n for n in now if inside(n)];ref=d['reference'];met=lambda ns:2*len(pair(ref,ns))/max(1,len(ref)+len(ns));diag[name]={'stable':met(d['raw']),'v1':met(d['prior']),'teacher':met(now)};print('teacher real diagnostic',name,{k:round(v*100,2) for k,v in diag[name].items()},flush=True)
    (OUT/'real-diagnostic.json').write_text(json.dumps(diag,indent=2))
if __name__=='__main__':main()
