"""Real-domain positive/unlabelled replay on authorized local guitar recordings.
Use corrected train-only reference regions and a separate local-band set with
conservative pseudo-label agreement. Never train on validation/test artists.
Local ID manifest is ignored by Git; no audio or references are fetched.
"""
import json,math,time
from pathlib import Path
import numpy as np
import torch
import torch.nn.functional as F
from dettato.transcriber import Transcriber
from dettato.transcriber.frontend import PITCH_LO,N_KEYS
from transfer import Adapter,capture,infer
from tta import input_clip
from pitchnet import WORK,DATA,SR,STEP,decode
from riffly.metal_adapter import merge_evidence
from multitrack_teacher import maps,metric as exact_metric
from multitrack_stress_teacher import degrade
from expanded_capture import pair
from expanded_head import model_maps
D=WORK/'expanded';C=WORK/'real-two-guitars';OUT=C/'consistency';SEED=83721

def base_probs(h,b,head,device):
    xx=h.reshape(-1,h.shape[-1]);bb=b.reshape(-1,2);out=[]
    with torch.no_grad():
        for i in range(0,len(xx),16000):
            sl=slice(i,i+16000);z,_=head(torch.from_numpy(xx[sl]).to(device).float(),torch.from_numpy(bb[sl]).to(device).float());out.append(torch.sigmoid(z).cpu().numpy())
    return np.concatenate(out).reshape(b.shape)

def target(ref,raw,p,q,hop,annotated):
    T=min(len(p),len(q));p=p[:T];q=q[:T];y=np.zeros((T,N_KEYS,2),np.float32);w=np.zeros_like(y);agree=(p>.70)&(q>.46);negative=(p<.13)&(q<.13)
    # Conservative agreement: a pseudo attack requires stored baseline evidence
    # plus strong acoustic evidence from isolated and original mixture views.
    rawmask=np.zeros((T,N_KEYS),bool);hints=np.zeros_like(rawmask)
    for n in raw:
        i=round(n['start']/hop);j=int(n['pitch'])-PITCH_LO
        if 0<=i<T and 0<=j<N_KEYS:
            rawmask[max(0,i-2):min(T,i+3),j]=True
            if any(n.get(k) for k in ('position_hint','eb_hint','d_hint')):hints[max(0,i-2):min(T,i+3),j]=True
    pos=agree[:,:,0]&rawmask;strong=pos & (hints|(p[:,:,0]>.87));y[:,:,0]=np.where(pos,np.maximum(.75,p[:,:,0]),0.);w[:,:,0]=np.where(strong,.75,np.where(pos,.40,np.where(negative[:,:,0],.30,0.)))
    y[:,:,1]=np.where(agree[:,:,1],np.maximum(.75,p[:,:,1]),0.);w[:,:,1]=np.where(agree[:,:,1],.35,np.where(negative[:,:,1],.20,0.))
    if annotated:
        # References can be incomplete or shifted. Exact positives dominate;
        # uncertain high-confidence unmatched candidates are not false labels.
        for n in ref:
            i=round(n['start']/hop);j=int(n['pitch'])-PITCH_LO;end=round(n['end']/hop)
            if not(0<=i<T and 0<=j<N_KEYS):continue
            for k in range(max(0,i-5),min(T,i+6)):
                value=math.exp(-.5*((k-i)*hop/.019)**2);y[k,j,0]=max(y[k,j,0],value);w[k,j,0]=max(w[k,j,0],.25+.75*value)
            y[i:min(T,max(i+1,end)),j,1]=1;w[i:min(T,max(i+1,end)),j,1]=.9
        w[:,:,0]=np.where((y[:,:,0]==0)&(w[:,:,0]>0),.40,w[:,:,0]);w[:,:,1]=np.where((y[:,:,1]==0)&(w[:,:,1]>0),.30,w[:,:,1])
    # Ignore window boundaries, because the next/previous attack may be outside.
    w[:round(.25/hop)]=0;w[max(0,T-round(.25/hop)):]=0;return y,w

def sampled(h,b,y,w,rng):
    T=min(len(h),len(y));h=h[:T].reshape(-1,h.shape[-1]);b=b[:T].reshape(-1,2);y=y[:T].reshape(-1,2);w=w[:T].reshape(-1,2)
    def pick(cond,n):
        ix=np.flatnonzero(cond);return rng.choice(ix,min(len(ix),n),replace=False)
    ids=np.unique(np.concatenate([pick((y[:,0]>.4)&(w[:,0]>0),1200),pick((y[:,1]>.6)&(w[:,1]>0),1600),pick((y[:,0]<.1)&(w[:,0]>0)&(b[:,0]>-2),1600),pick((y[:,1]<.1)&(w[:,1]>0)&(b[:,1]>-1),1200),pick(w.max(1)>0,1500)]));return h[ids],b[ids],y[ids].astype(np.float16),w[ids].astype(np.float16)

def capture_all(engine,head,device,m):
    cache=OUT/'cells';cache.mkdir(exist_ok=True);rng=np.random.default_rng(SEED);clock=time.monotonic()
    for i,r in enumerate(m):
        f=cache/f'{i:02}.npz'
        if f.exists():continue
        folder=Path('/jobs')/r['id'];stem=input_clip(folder/'guitar.wav');mix=input_clip(folder/'audio.wav');T=min(len(stem),len(mix));stem=stem[:T];mix=mix[:T];dur=T/SR
        raw=json.loads((D/'consistency-raw'/f"{r['name']}.json").read_text(encoding='utf-8-sig'));samples=[];annotated=r['source']=='annotated'
        if annotated:
            cuts=[(float(a),min(float(a)+12.,float(reg['end']),dur),reg['reference']) for reg in r['regions'] for a in np.arange(reg['start'],reg['end'],12.) if a<dur and min(float(a)+12.,float(reg['end']),dur)-a>=3]
        else:
            cuts=[(float(a),min(float(a)+12.,dur),[]) for a in np.linspace(5,max(5,dur-17),10)]
        for k,(a,b,ref) in enumerate(cuts):
            lo=round(a*SR);hi=round(b*SR);x=stem[lo:hi];o=mix[lo:hi];h,bb=capture(engine,x);pt=base_probs(h,bb,head,device);qt=maps(engine,o);local=lambda ns:[dict(n,start=n['start']-a,end=n['end']-a) for n in ns if a<=n['start']<b];y,w=target(local(ref),local(raw),pt,qt,engine.hop,annotated)
            if k%2:
                del h,bb;xx,_=degrade(x,rng,False);h,bb=capture(engine,xx)
            samples.append(sampled(h,bb,y,w,rng));del h,bb,pt,qt,y,w
        if samples:np.savez(f,x=np.concatenate([s[0] for s in samples]),b=np.concatenate([s[1] for s in samples]),y=np.concatenate([s[2] for s in samples]),w=np.concatenate([s[3] for s in samples]));print('consistency capture',i+1,len(m),'annotated',annotated,'cells',sum(len(s[0]) for s in samples),'seconds',round(time.monotonic()-clock,1),flush=True)

def train(engine,device,m):
    paths=sorted((OUT/'cells').glob('*.npz'));xx=[];bb=[];yy=[];ww=[]
    for p in paths:
        z=np.load(p);xx.append(z['x']);bb.append(z['b']);yy.append(z['y']);ww.append(z['w'])
    X,B,Y,W=map(np.concatenate,(xx,bb,yy,ww));del xx,bb,yy,ww
    from multitrack_teacher import data
    clean=data(sorted((C/'teacher/cells').glob('train-*.npz')));stress=data(sorted((C/'stress-teacher/cells').glob('train-*.npz')));valid=data(sorted((C/'stress-teacher/cells').glob('validation-*.npz')))
    rng=np.random.default_rng(SEED);head=Adapter(engine.channels).to(device);init=C/'stress-teacher/head.pt';head.load_state_dict(torch.load(init if init.exists() else C/'teacher/teacher-head.pt',weights_only=True));opt=torch.optim.AdamW(head.parameters(),lr=1.5e-4,weight_decay=.012);best=1e9
    def tensor(z,ids):return [torch.from_numpy(a[ids]).to(device).float() for a in z]
    def real_loss(x,b,y,w):
        z,d=head(x,b);l=F.binary_cross_entropy_with_logits(z,y,reduction='none');return (l[:,0]*w[:,0]).sum()/w[:,0].sum().clamp_min(1)+.35*(l[:,1]*w[:,1]).sum()/w[:,1].sum().clamp_min(1)+.015*d.square().mean()
    def exact_loss(x,b,y,q):
        z,d=head(x,b);l=F.binary_cross_entropy_with_logits(z,y,reduction='none');return l[:,0].mean()+.45*l[:,1].mean()+.015*d.square().mean()
    for epoch in range(8):
        head.train()
        for ids in np.array_split(rng.permutation(len(X)),max(1,len(X)//1024)):
            ic=rng.integers(0,len(clean[0]),256);ist=rng.integers(0,len(stress[0]),384);l=.5*real_loss(*tensor((X,B,Y,W),ids))+.2*exact_loss(*tensor(clean,ic))+.3*exact_loss(*tensor(stress,ist));opt.zero_grad(set_to_none=True);l.backward();torch.nn.utils.clip_grad_norm_(head.parameters(),2);opt.step()
        head.eval()
        with torch.no_grad():v=float(np.mean([float(exact_loss(*tensor(valid,i))) for i in np.array_split(np.arange(len(valid[0])),max(1,len(valid[0])//4096))]))
        print('consistency epoch',epoch+1,'stress val loss',round(v,5),flush=True)
        if v<best:best=v;torch.save({k:v.detach().cpu() for k,v in head.state_dict().items()},OUT/'head.pt')
    head.load_state_dict(torch.load(OUT/'head.pt',weights_only=True));head.eval();return head

def evaluate(engine,head,device):
    manifest=json.loads((D/'real-manifest-calibrated.json').read_text());name=next(n for n,v in manifest.items() if v['split']=='validation');r=manifest[name];d=json.loads((D/'mix-verifier'/f'{name}-events.json').read_text());raw=json.loads((DATA/'multi-metal'/f'{name}.raw.json').read_text());x=input_clip(DATA/'multi-metal'/f'{name}.stem.wav');p=model_maps(engine,head,x,device);inside=lambda n:any(z['start']<=n['start']<z['end'] for z in r['regions']);ref=d['reference'];met=lambda ns:(len(pair(ref,ns)),2*len(pair(ref,ns))/max(1,len(ref)+len(ns)));bh,_=met(d['prior']);rank=[]
    for a,b in [(a,b) for a in (.25,.35,.45,.55,.65) for b in (.30,.40,.50,.60)]:
        alt=decode(p,len(x)/SR,a,b)
        for pr,add in [(a,b) for a in (.0,.10,.20,.25,.30,.40) for b in (.45,.55,.65,.75,.85,.95,1.1)]:
            n,_=merge_evidence(raw,alt,p,pr,add);h,v=met([n for n in n if inside(n)]);
            if h>=.98*bh:rank.append((v,(a,b,pr,add)))
    score,policy=max(rank,key=lambda z:z[0]) if rank else (0.,(.45,.5,.25,.65));(OUT/'frozen.json').write_text(json.dumps({'real_validation_f1':score,'policy':policy},indent=2));print('CONSISTENCY FROZEN',score,policy,flush=True);result={}
    for name,r in manifest.items():
        if r['split']!='test':continue
        d=json.loads((D/'mix-verifier'/f'{name}-events.json').read_text());x=input_clip(DATA/'multi-metal'/f'{name}.stem.wav');p=model_maps(engine,head,x,device);raw=json.loads((DATA/'multi-metal'/f'{name}.raw.json').read_text());a,b,pr,add=policy;n,_=merge_evidence(raw,decode(p,len(x)/SR,a,b),p,pr,add);n=[x for x in n if any(z['start']<=x['start']<z['end'] for z in r['regions'])];ref=d['reference'];metric=lambda ns:2*len(pair(ref,ns))/max(1,len(ref)+len(ns));z={k:metric(ns) for k,ns in [('stable',d['raw']),('v1',d['prior']),('consistency',n)]};result[name]=z;print('consistency diagnostic',name,{k:round(v*100,2) for k,v in z.items()},flush=True)
    (OUT/'test.json').write_text(json.dumps(result,indent=2))

def main():
    OUT.mkdir(exist_ok=True);torch.manual_seed(SEED);torch.set_num_threads(3);device=torch.device('cuda');m=json.loads((D/'local-consistency-manifest.json').read_text());assert all(r['split']=='train' for r in m);engine=Transcriber.from_pretrained('cuda');head=Adapter(engine.channels).to(device);head.load_state_dict(torch.load(WORK/'transfer-head.pt',weights_only=True,map_location=device));head.eval();capture_all(engine,head,device,m);new=train(engine,device,m);evaluate(engine,new,device)
if __name__=='__main__':main()
