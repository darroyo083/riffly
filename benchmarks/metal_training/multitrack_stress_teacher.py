"""Domain-randomized local two-guitar mixtures; exact guitar onset labels.
Simulate separation leakage and smooth spectral attenuation with original
procedural noise/tone signals. Never use a test recording for training.
"""
import json,math,time
from pathlib import Path
import numpy as np
import soundfile as sf
from scipy.signal import stft,istft,butter,sosfilt
from scipy.ndimage import gaussian_filter
import torch
import torch.nn.functional as F
from dettato import Dettato
from transfer import Adapter,capture,infer
from tta import input_clip
from pitchnet import WORK,DATA,SR,STEP,decode
from riffly.metal_adapter import merge_evidence
from multitrack_teacher import reference,target,maps,sample,data,metric,raw_notes
from expanded_head import model_maps
from expanded_capture import pair
D=WORK/'real-two-guitars';OUT=D/'stress-teacher';SEED=23761

def degrade(x,rng,strong):
    n=len(x);t=np.arange(n,dtype=np.float32)/SR;level=float(np.sqrt(np.mean(x*x)))
    # Smooth masks approximate missed bins and separator pumping while retaining
    # the original timing and keeping all true guitar notes observable.
    f,ts,z=stft(x,fs=SR,nperseg=1024,noverlap=768,boundary='zeros');coarse=rng.normal(size=z.shape).astype(np.float32);mask=gaussian_filter(coarse,(7,8));mask=(mask-mask.mean())/max(1e-5,mask.std());strength=.30 if strong else .14;gain=np.clip(.87+strength*mask,.33 if strong else .58,1.08);_,y=istft(z*gain,fs=SR,nperseg=1024,noverlap=768,boundary=True);y=y[:n];y=np.pad(y,(0,max(0,n-len(y)))).astype(np.float32)
    if strong:
        y=sosfilt(butter(2,[45,6500],btype='bandpass',fs=SR,output='sos'),y).astype(np.float32)
    # Non-guitar interference is original procedural sound, not music fetched
    # from elsewhere. Bass-like bursts, formant tones and percussive noise.
    bleed=np.zeros(n,np.float32);ts0=float(rng.uniform(0,.15));step=float(rng.uniform(.15,.43))
    while ts0<t[-1]:
        start=int(ts0*SR);length=min(n-start,int(rng.uniform(.07,.22)*SR));u=np.arange(length)/SR;freq=float(rng.choice([43.,49.,55.,62.,73.,82.,92.5]));env=np.minimum(1,u/.012)*np.exp(-u/rng.uniform(.07,.17));sig=(np.sin(2*np.pi*freq*u)+.33*np.sin(2*np.pi*2*freq*u)+.12*np.sin(2*np.pi*3*freq*u))*env;bleed[start:start+length]+=sig.astype(np.float32)*.65;ts0+=step*rng.uniform(.85,1.15)
    for ts0 in np.arange(float(rng.uniform(0,.15)),t[-1],float(rng.uniform(.18,.36))):
        start=int(ts0*SR);length=min(n-start,int(.11*SR));u=np.arange(length)/SR;noise=rng.normal(size=length)*np.exp(-u/.018);bleed[start:start+length]+=noise.astype(np.float32)*.34
    # Formant-like low-amplitude sustained non-guitar tone; no melody model.
    freq=float(rng.uniform(105,220));phase=2*np.pi*(freq*t+.3*np.sin(2*np.pi*.7*t));formant=(np.sin(phase)+.36*np.sin(3*phase)+.22*np.sin(5*phase))*(.5+.5*np.sin(2*np.pi*.41*t))**2;bleed+=formant.astype(np.float32)*.18
    noise=rng.normal(size=n).astype(np.float32);bleed+=noise*.025
    snr=float(rng.uniform(9.,14.) if strong else rng.uniform(17.,23.));bleed*=level*10**(-snr/20)/max(1e-6,float(np.sqrt(np.mean(bleed*bleed))));out=y+bleed;out*=min(1.,.95/max(1e-6,float(np.max(np.abs(out)))));return out.astype(np.float32),snr

def ensure_audio(m):
    for split,rows in m['splits'].items():
        for i,r in enumerate(rows):
            x=input_clip(D/r['path']/'mix.wav')
            for k in (0,1):
                tag=f'{split}-{i:03d}-{k}';p=OUT/'audio'/f'{tag}.wav'
                if p.exists():continue
                rng=np.random.default_rng(SEED+i*10+k+{'train':0,'validation':10000,'test':20000}[split]);y,snr=degrade(x,rng,bool(k));assert len(y)==len(x);sf.write(p,y,SR,subtype='FLOAT')
    print('stress audio ready',flush=True)

def capture_all(pipeline,m,base,device):
    engine=pipeline.transcriber;start=time.monotonic();rng=np.random.default_rng(SEED);C=OUT/'cells'
    for split in ('train','validation','test'):
        for i,r in enumerate(m['splits'][split]):
            path=D/r['path'];ref,z=reference(path);duration=z['duration'];tags=[f'{split}-{i:03d}-{k}' for k in (0,1)];
            if all((C/f'{tag}.json').exists() for tag in tags):continue
            teacher=None
            if split!='test':teacher=np.maximum(maps(engine,input_clip(path/'guitar1.wav')),maps(engine,input_clip(path/'guitar2.wav')))
            for tag in tags:
                info=C/f'{tag}.json';f=C/f'{tag}.npz';qfile=C/f'{tag}-v1.npy';audio=OUT/'audio'/f'{tag}.wav';x=input_clip(audio)
                if info.exists():continue
                if split!='test':
                    h,b=capture(engine,x);y=target(z,h.shape[0],engine.hop);xx,bb,yy,tt=sample(h,b,y,teacher,rng,engine.hop);np.savez(f,x=xx,b=bb,y=yy,teacher=tt);del h,b,y,xx,bb,yy,tt
                if split!='train':
                    raw=raw_notes(pipeline,audio,duration);q=infer(engine,base,x,device);np.save(qfile,q.astype(np.float16));info.write_text(json.dumps({'reference':ref,'raw':raw,'duration':duration}))
                else:info.write_text(json.dumps({'reference_count':len(ref),'duration':duration}))
            if (i+1)%4==0 or i+1==len(m['splits'][split]):print('stress capture',split,i+1,'/',len(m['splits'][split]),'seconds',round(time.monotonic()-start,1),flush=True)

def train(engine,device):
    C=OUT/'cells';x,b,y,q=data(sorted(C.glob('train-*.npz')));xv,bv,yv,qv=data(sorted(C.glob('validation-*.npz')));xc,bc,yc,qc=data(sorted((D/'teacher/cells').glob('train-*.npz')));real=[WORK/'expanded'/f'{n}-cells.npz' for n,r in json.loads((WORK/'expanded/real-manifest-calibrated.json').read_text()).items() if r['split']=='train'];xr,br,yr,qr=data(real,False)
    rng=np.random.default_rng(SEED);head=Adapter(engine.channels).to(device);head.load_state_dict(torch.load(D/'teacher/teacher-head.pt',weights_only=True));opt=torch.optim.AdamW(head.parameters(),lr=2.2e-4,weight_decay=.012);best=1e9
    def tensor(z,ids):return [torch.from_numpy(a[ids]).to(device).float() for a in z]
    def loss(x,b,y,q,distill=True):
        z,d=head(x,b);l=F.binary_cross_entropy_with_logits(z,y,reduction='none');base=l[:,0].mean()+.45*l[:,1].mean()+.018*d.square().mean()
        if not distill:return base
        valid=(q>=0)&((q-y).abs()<=.35);soft=F.binary_cross_entropy_with_logits(z,q.clamp(0,1),reduction='none');return base+.20*(soft*valid).sum()/valid.sum().clamp_min(1)
    for epoch in range(10):
        head.train()
        for ids in np.array_split(rng.permutation(len(x)),max(1,len(x)//1024)):
            ic=rng.integers(0,len(xc),max(256,len(ids)//3));ir=rng.integers(0,len(xr),max(256,len(ids)//3));l=.55*loss(*tensor((x,b,y,q),ids))+.20*loss(*tensor((xc,bc,yc,qc),ic))+.25*loss(*tensor((xr,br,yr,qr),ir),distill=False);opt.zero_grad(set_to_none=True);l.backward();torch.nn.utils.clip_grad_norm_(head.parameters(),2);opt.step()
        head.eval()
        with torch.no_grad():val=float(np.mean([float(loss(*tensor((xv,bv,yv,qv),i),distill=False)) for i in np.array_split(np.arange(len(xv)),max(1,len(xv)//4096))]))
        print('stress epoch',epoch+1,'validation',round(val,5),flush=True)
        if val<best:best=val;torch.save({k:v.detach().cpu() for k,v in head.state_dict().items()},OUT/'head.pt')
    head.load_state_dict(torch.load(OUT/'head.pt',weights_only=True));head.eval();return head

def getrow(engine,head,device,tag):
    c=OUT/'cells';r=json.loads((c/f'{tag}.json').read_text());q=np.load(c/f'{tag}-v1.npy').astype(np.float32);f=c/f'{tag}-new.npy'
    if f.exists():p=np.load(f).astype(np.float32)
    else:p=infer(engine,head,input_clip(OUT/'audio'/f'{tag}.wav'),device);np.save(f,p.astype(np.float16))
    v,_=merge_evidence(r['raw'],decode(q,r['duration'],.45,.5),q,.25,.65);return r,p,v

def main():
    torch.manual_seed(SEED);torch.set_num_threads(3);device=torch.device('cuda');OUT.mkdir(exist_ok=True);(OUT/'audio').mkdir(exist_ok=True);(OUT/'cells').mkdir(exist_ok=True);m=json.loads((D/'manifest.json').read_text());ensure_audio(m);pipe=Dettato.from_pretrained('cuda');engine=pipe.transcriber;base=Adapter(engine.channels).to(device);base.load_state_dict(torch.load(WORK/'transfer-head.pt',weights_only=True,map_location=device));base.eval();capture_all(pipe,m,base,device);head=train(engine,device)
    val=[getrow(engine,head,device,f'validation-{i:03d}-{k}') for i,r in enumerate(m['splits']['validation']) for k in (0,1)];basev=[metric(r,v) for r,p,v in val];meta=json.loads((WORK/'expanded/real-manifest-calibrated.json').read_text());name=next(n for n,v in meta.items() if v['split']=='validation');row=meta[name];d=json.loads((WORK/'expanded/mix-verifier'/f'{name}-events.json').read_text());raw=json.loads((DATA/'multi-metal'/f'{name}.raw.json').read_text());p=model_maps(engine,head,input_clip(DATA/'multi-metal'/f'{name}.stem.wav'),device);inside=lambda n:any(z['start']<=n['start']<z['end'] for z in row['regions']);dur=p.shape[1]*STEP
    def real(n):
        h=len(pair(d['reference'],n));return {'hits':h,'f1':2*h/max(1,len(n)+len(d['reference']))}
    rb=real(d['prior']);rank=[]
    for a,b in [(a,b) for a in (.25,.35,.45,.55,.65) for b in (.30,.40,.50,.60)]:
        ra=decode(p,dur,a,b);ca=[decode(q,r['duration'],a,b) for r,q,v in val]
        for pr,add in [(a,b) for a in (.0,.10,.20,.25,.30,.40) for b in (.45,.55,.65,.75,.85,.95,1.1)]:
            rr=real([n for n in merge_evidence(raw,ra,p,pr,add)[0] if inside(n)]);ms=[metric(r,merge_evidence(r['raw'],alt,q,pr,add)[0]) for (r,q,v),alt in zip(val,ca)]
            if rr['hits']<.98*rb['hits'] or sum(z['hits'] for z in ms)<.98*sum(z['hits'] for z in basev):continue
            f=float(np.mean([z['f1'] for z in ms]));rank.append((.6*rr['f1']+.4*f,(a,b,pr,add),rr['f1'],f))
    win=max(rank,key=lambda z:z[0]) if rank else (0.,(.45,.5,.25,.65),0.,0.);policy=win[1];(OUT/'frozen.json').write_text(json.dumps({'score':win[0],'policy':policy,'real_val_f1':win[2],'stress_val_f1':win[3]},indent=2));print('STRESS FROZEN',win,flush=True)
    result={}
    for i,r in enumerate(m['splits']['test']):
        for k in (0,1):
            tag=f'test-{i:03d}-{k}';r,p,v=getrow(engine,head,device,tag);a,b,pr,add=policy;n,_=merge_evidence(r['raw'],decode(p,r['duration'],a,b),p,pr,add);z={k:metric(r,ns) for k,ns in [('stable',r['raw']),('v1',v),('stress',n)]};result[tag]=z;print('stress test',tag,{k:round(v['f1']*100,2) for k,v in z.items()},flush=True)
    (OUT/'test.json').write_text(json.dumps(result,indent=2));print('STRESS MACRO',{k:round(float(np.mean([r[k]['f1'] for r in result.values()]))*100,2) for k in ('stable','v1','stress')},flush=True)
    diag={}
    for name,row in meta.items():
        if row['split']!='test':continue
        d=json.loads((WORK/'expanded/mix-verifier'/f'{name}-events.json').read_text());x=input_clip(DATA/'multi-metal'/f'{name}.stem.wav');p=model_maps(engine,head,x,device);raw=json.loads((DATA/'multi-metal'/f'{name}.raw.json').read_text());a,b,pr,add=policy;n,_=merge_evidence(raw,decode(p,len(x)/SR,a,b),p,pr,add);n=[x for x in n if any(z['start']<=x['start']<z['end'] for z in row['regions'])];ref=d['reference'];met=lambda ns:2*len(pair(ref,ns))/max(1,len(ref)+len(ns));diag[name]={k:met(ns) for k,ns in [('stable',d['raw']),('v1',d['prior']),('stress',n)]};print('stress real diagnostic',name,{k:round(v*100,2) for k,v in diag[name].items()},flush=True)
    (OUT/'real-diagnostic.json').write_text(json.dumps(diag,indent=2))
if __name__=='__main__':main()
