"""Experimental pitch-equivariant onset/activation model for local guitar data.

Uses only audio and annotations enumerated in a fixed local manifest. All
transpositions/mixtures are of those training excerpts. Held-out songs are
never used in training or threshold selection. No network access required.
"""
from __future__ import annotations
import argparse, json, math, random, time, os
from collections import defaultdict
from bisect import bisect_left,bisect_right
from fractions import Fraction
from pathlib import Path
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly, butter, sosfilt
import torch
from torch import nn
import torch.nn.functional as F

SR=22050; HOP=220; STEP=HOP/SR; LOW=28; HIGH=91; P=HIGH-LOW+1; C=22
WORK=Path('/work'); DATA=Path('/data')
SEED=8123


def read(row):
    p=DATA/row['audio']; x,sr=sf.read(p,dtype='float32',always_2d=True);x=x.mean(1)
    if sr!=SR:
        f=Fraction(SR,sr);x=resample_poly(x,f.numerator,f.denominator).astype(np.float32)
    notes=json.loads((DATA/row['reference']).read_bytes())['notes']
    return norm(x),[{'start':float(n['start']),'end':float(n['end']),'pitch':int(n['pitch'])} for n in notes if n['end']>n['start']]


def norm(x):
    x=np.asarray(x,np.float32); return x/max(1e-5,float(np.sqrt(np.mean(x*x))))*.12


def augment(x,notes,rng,shift=None,force_drive=False):
    shift=int(rng.choice([-5,-3,-2,0,0,0,2,3,5])) if shift is None else shift
    if shift:
        ratio=2**(shift/12);f=Fraction(1/ratio).limit_denominator(512)
        x=resample_poly(x,f.numerator,f.denominator).astype(np.float32)
        actual_rate=f.denominator/f.numerator
        notes=[{'start':n['start']/actual_rate,'end':n['end']/actual_rate,'pitch':n['pitch']+shift} for n in notes]
    x=norm(x)
    if force_drive or rng.random()<.80:
        gain=float(rng.uniform(1.7,7));x=np.tanh(x*gain/.12).astype(np.float32)
        if rng.random()<.5:x=np.clip(x,-.75,.75)
    # Broad amp / cabinet response, with independent low cut and treble attenuation.
    lo=float(rng.uniform(45,180));hi=float(rng.uniform(2600,8200))
    x=sosfilt(butter(2,[lo,hi],btype='bandpass',fs=SR,output='sos'),x).astype(np.float32)
    if rng.random()<.45:
        d=int(rng.uniform(.012,.065)*SR);echo=np.zeros_like(x);echo[d:]=x[:-d];x=x+float(rng.uniform(.03,.22))*echo
    x=norm(x)
    if rng.random()<.35:x=x+(rng.normal(0,float(rng.uniform(.0008,.008)),len(x))).astype(np.float32)
    return norm(x),notes


def mix(rows,rng):
    seconds=float(rng.choice([9,11,13,15]));length=round(seconds*SR);mix=np.zeros(length,np.float32);notes=[]
    for i,row in enumerate(rows):
        x,n=read(row);x,n=augment(x,n,rng,force_drive=True)
        offset=round(float(rng.uniform(0,.8) if i else 0)*SR)
        start=max(0,round(float(rng.uniform(0,max(0,len(x)/SR-seconds)))*SR))
        count=min(len(x)-start,length-offset)
        if count<=0:continue
        mix[offset:offset+count]+=float(rng.uniform(.5,1.3))*x[start:start+count]
        for note in n:
            a=note['start']-start/SR+offset/SR;b=note['end']-start/SR+offset/SR
            if a>=0 and a<seconds and b>a:
                notes.append({**note,'start':a,'end':min(seconds,b)})
    if rng.random()<.25:mix=np.tanh(mix*3)
    return norm(mix),notes


def interp(mag,freqs,n_fft):
    """Linear interpolation at musical frequencies, masking beyond Nyquist."""
    idx=freqs*n_fft/SR;lo=idx.floor().long().clamp(0,mag.shape[0]-1);hi=(lo+1).clamp(0,mag.shape[0]-1);frac=(idx-idx.floor()).clamp(0,1)
    out=mag[lo]*(1-frac[...,None])+mag[hi]*frac[...,None]
    return out*(freqs<SR/2)[...,None]


@torch.no_grad()
def features(x,device):
    x=torch.as_tensor(norm(x),device=device,dtype=torch.float32)
    p=torch.arange(LOW,HIGH+1,device=device,dtype=torch.float32);f=440*2**((p-69)/12)
    parts=torch.arange(1,7,device=device,dtype=torch.float32)[:,None]*f[None,:]
    def spec(nfft,win):
        z=torch.stft(x,n_fft=nfft,hop_length=HOP,win_length=win,window=torch.hann_window(win,device=device),center=True,return_complex=True).abs()
        return torch.log1p(100*z/z.amax().clamp_min(.001))/math.log(101)
    long=spec(8192,4096);short=spec(4096,1536)
    l=interp(long,parts,8192); left=interp(long,parts*2**(-.65/12),8192);right=interp(long,parts*2**(.65/12),8192)
    contrast=l-(left+right)*.5
    s=interp(short,parts[:4],4096);flux=F.pad(s[:,:,1:]-s[:,:,:-1],(1,0)).clamp(-1,1)
    sub=interp(long,torch.stack([f/2,f/3]),8192)
    return torch.cat([l,contrast,s,flux,sub],0).permute(0,2,1).contiguous().cpu().numpy().astype(np.float16)


def targets(notes,frames):
    y=np.zeros((2,frames,P),np.uint8)
    for n in notes:
        p=n['pitch']-LOW
        if not 0<=p<P:continue
        a=round(n['start']/STEP);b=round(n['end']/STEP)
        if a<0 or a>=frames:continue
        # A three-frame target allows limited transcription annotation jitter.
        y[0,max(0,a-1):min(frames,a+2),p]=1
        y[1,a:min(frames,max(a+1,b)),p]=1
    return y


def prepare(manifest,device):
    cache=WORK/'features';cache.mkdir(exist_ok=True);rng=np.random.default_rng(SEED);index={k:[] for k in ('train','validation','test')}
    def cache_one(split,tag,x,n,meta):
        fp=cache/(tag+'-x.npy');yp=cache/(tag+'-y.npy');jp=cache/(tag+'.json')
        if not (fp.is_file() and yp.is_file() and jp.is_file()):
            v=features(x,device);y=targets(n,v.shape[1]);np.save(fp,v);np.save(yp,y)
            jp.write_text(json.dumps({'notes':n,'duration':len(x)/SR,'meta':meta}),encoding='utf-8')
        index[split].append(tag)
    for split in ('train','validation','test'):
        for i,row in enumerate(manifest[split]):
            x,n=read(row);cache_one(split,f'{split}-{i:03d}-base',x,n,row)
            if split=='train':
                k=3 if row['instrument']=='electric' else 1
                for variant in range(k):
                    y,nn=augment(x,n,rng,force_drive=(row['instrument']=='electric' or variant==0))
                    cache_one(split,f'train-{i:03d}-aug{variant}',y,nn,row)
            if (i+1)%25==0:print('prepare',split,i+1,'/',len(manifest[split]),flush=True)
    train=manifest['train'];elect=[r for r in train if r['instrument']=='electric']
    for i in range(108):
        rows=[];used=set()
        for k in range(2+(i%3==0)):
            pool=elect if (i%2==0 and k<2 and elect) else train
            options=[r for r in pool if r['group'] not in used];row=options[int(rng.integers(len(options)))];rows.append(row);used.add(row['group'])
        x,n=mix(rows,rng);cache_one('train',f'train-mix-{i:03d}',x,n,{'mix_groups':sorted(used),'instrument':'electric_mix'})
        if (i+1)%20==0: print('prepare mixes',i+1,'/108',flush=True)
    (WORK/'feature-index.json').write_text(json.dumps(index),encoding='utf-8');return index


class Block(nn.Module):
    def __init__(self,width,dt,dp):
        super().__init__();self.net=nn.Sequential(nn.Conv2d(width,width,3,padding=(dt,dp),dilation=(dt,dp),groups=width),nn.GroupNorm(4,width),nn.SiLU(),nn.Conv2d(width,width,1),nn.GroupNorm(4,width),nn.SiLU())
    def forward(self,x):return x+self.net(x)

class PitchNet(nn.Module):
    def __init__(self,width=32):
        super().__init__();self.net=nn.Sequential(nn.Conv2d(C,width,3,padding=1),nn.GroupNorm(4,width),nn.SiLU(),*(Block(width,dt,dp) for dt,dp in [(1,1),(2,2),(4,4),(8,12),(1,1)]),nn.Conv2d(width,2,1))
    def forward(self,x):return self.net(x)


def load_arrays(tags):
    # Windows bind-mount random mmap reads starve the GPU. The complete
    # float16 training set fits comfortably within our 6 GiB container.
    cache=WORK/'features';out=[]
    for i,t in enumerate(tags):
        out.append((np.load(cache/(t+'-x.npy')),np.load(cache/(t+'-y.npy'))))
        if (i+1)%100==0:print('RAM cache',i+1,'/',len(tags),flush=True)
    return out


def batch(arrays,idx,rng,crop=160):
    xs=[];ys=[]
    for i in idx:
        x,y=arrays[i];t=x.shape[1];start=int(rng.integers(max(1,t-crop+1)));a=x[:,start:start+crop];b=y[:,start:start+crop]
        if a.shape[1]<crop:
            pad=crop-a.shape[1];a=np.pad(a,((0,0),(0,pad),(0,0)));b=np.pad(b,((0,0),(0,pad),(0,0)))
        xs.append(a);ys.append(b)
    return torch.from_numpy(np.stack(xs)),torch.from_numpy(np.stack(ys))


@torch.no_grad()
def predict(model,feature,device):
    T=feature.shape[1];out=[];pad=40
    for a in range(0,T,512):
        b=min(T,a+512);l=max(0,a-pad);r=min(T,b+pad)
        inp=torch.as_tensor(np.array(feature[:,l:r],dtype=np.float32),device=device).unsqueeze(0)
        with torch.autocast(device_type='cuda',dtype=torch.float16,enabled=device.type=='cuda'):
            p=torch.sigmoid(model(inp))[0,:,a-l:b-l]
        out.append(p.float().cpu().numpy())
    return np.concatenate(out,axis=1)


def decode(pred,duration,threshold=.55,active=.35,min_gap=.05):
    onset,frame=pred;T=onset.shape[0];notes=[];gap=max(2,round(min_gap/STEP))
    for j in range(P):
        o=onset[:,j];f=frame[:,j]
        maxima=np.flatnonzero((o>=threshold)&(o>=np.r_[0,o[:-1]])&(o>=np.r_[o[1:],0]))
        # Suppress local duplicate peaks; retain distinct repeated attacks.
        chosen=[]
        for i in sorted(maxima,key=lambda i:-o[i]):
            if all(abs(i-k)>=gap for k in chosen) and max(f[max(0,i-1):min(T,i+4)],default=0)>=active*.7:chosen.append(int(i))
        chosen.sort()
        for k,i in enumerate(chosen):
            end_limit=chosen[k+1] if k+1<len(chosen) else T;end=min(end_limit,i+3)
            while end<end_limit and end<T:
                if max(f[end:min(T,end+3)],default=0)<active:break
                end+=1
            t=i*STEP;stop=min(duration,max(t+.015,end*STEP))
            if t<duration and stop>t:notes.append({'pitch':j+LOW,'start':t,'end':stop,'confidence':float(o[i])})
    return sorted(notes,key=lambda n:n['start'])


def measure(ref,notes,tol=.05):
    by=defaultdict(list)
    for j,n in enumerate(notes):by[n['pitch']].append((n['start'],j))
    for v in by.values():v.sort()
    pairs=[]
    for i,n in enumerate(ref):
        g=by[n['pitch']];t=n['start'];a=bisect_left(g,(t-tol,-1));b=bisect_right(g,(t+tol,len(notes)))
        pairs.extend((abs(t-s),i,j) for s,j in g[a:b])
    used=set();found=set()
    for _,i,j in sorted(pairs):
        if i not in found and j not in used:found.add(i);used.add(j)
    return len(found),len(ref),len(notes)


def infer_rows(model,tags,device):
    rows=[];cache=WORK/'features'
    for t in tags:
        x=np.load(cache/(t+'-x.npy'),mmap_mode='r');meta=json.loads((cache/(t+'.json')).read_text());prob=predict(model,x,device);rows.append((t,meta,prob))
    return rows


def validate(rows, threshold=.55, active=.35):
    sums=defaultdict(lambda:[0,0,0])
    for _,meta,p in rows:
        n=decode(p,meta['duration'],threshold,active);m=measure(meta['notes'],n)
        for g in ('all',meta['meta']['instrument']):
            for i,v in enumerate(m):sums[g][i]+=v
    return {k:{'hits':v[0],'reference':v[1],'predicted':v[2],'f1':2*v[0]/max(1,v[1]+v[2])} for k,v in sums.items()}


def fit_model(index,device,epochs=10,resume=False):
    rng=np.random.default_rng(SEED+int(resume));model=PitchNet().to(device);arrays=load_arrays(index['train']);opt=torch.optim.AdamW(model.parameters(),lr=.0006 if resume else .0015,weight_decay=.005)
    scheduler=torch.optim.lr_scheduler.CosineAnnealingLR(opt,T_max=epochs,eta_min=.00008 if resume else .0002);scaler=torch.amp.GradScaler('cuda',enabled=device.type=='cuda');weights=torch.tensor([14.,3.],device=device).view(1,2,1,1)
    best=-1.;hist=[]
    if resume:
        model.load_state_dict(torch.load(WORK/'best-pitchnet.pt',weights_only=True,map_location=device));model.eval()
        base=validate(infer_rows(model,index['validation'],device));best=.6*base['all']['f1']+.4*base.get('electric',base['all'])['f1']
        if (WORK/'training-history.json').exists():hist=json.loads((WORK/'training-history.json').read_text())
    start_epoch=len(hist)
    for epoch in range(epochs):
        model.train();indices=np.tile(np.arange(len(arrays)),2);rng.shuffle(indices);loss_total=0.;steps=0;started=time.monotonic()
        for offset in range(0,len(indices),8):
            x,y=batch(arrays,indices[offset:offset+8],rng);x=x.to(device,non_blocking=True).float();y=y.to(device,non_blocking=True).float()
            opt.zero_grad(set_to_none=True)
            with torch.autocast(device_type='cuda',dtype=torch.float16,enabled=device.type=='cuda'):
                pred=model(x);losses=F.binary_cross_entropy_with_logits(pred,y,pos_weight=weights,reduction='none');loss=losses[:,0].mean()+.65*losses[:,1].mean()
            scaler.scale(loss).backward();scaler.unscale_(opt);torch.nn.utils.clip_grad_norm_(model.parameters(),3.);scaler.step(opt);scaler.update();loss_total+=float(loss.detach());steps+=1
        scheduler.step();model.eval();rows=infer_rows(model,index['validation'],device);m=validate(rows);score=.6*m['all']['f1']+.4*m.get('electric',m['all'])['f1'];line={'epoch':start_epoch+epoch+1,'loss':loss_total/steps,'validation':m,'seconds':round(time.monotonic()-started,1)};hist.append(line);print(json.dumps(line),flush=True)
        if score>best:
            best=score;torch.save({k:v.detach().cpu() for k,v in model.state_dict().items()},WORK/'best-pitchnet.pt');print('checkpoint',start_epoch+epoch+1,round(score,4),flush=True)
        (WORK/'training-history.json').write_text(json.dumps(hist,indent=2))
    model.load_state_dict(torch.load(WORK/'best-pitchnet.pt',weights_only=True,map_location=device));model.eval();return model


def freeze(model,index,device):
    rows=infer_rows(model,index['validation'],device)
    ranked=[]
    for th in (.35,.45,.55,.65,.75,.85):
        for act in (.25,.35,.45):
            m=validate(rows,th,act);score=.6*m['all']['f1']+.4*m.get('electric',m['all'])['f1'];ranked.append((score,th,act,m))
    _,th,act,m=max(ranked,key=lambda r:r[0]);frozen={'threshold':th,'active':act,'validation':m};(WORK/'frozen.json').write_text(json.dumps(frozen,indent=2));print('FROZEN',json.dumps(frozen),flush=True)
    # Persist predictions for independent model comparison; raw notes stay private.
    for split in ('validation','test'):
        rows=infer_rows(model,index[split],device);m=validate(rows,th,act);print('EVAL',split,json.dumps(m),flush=True)
        out=[]
        for tag,meta,p in rows:
            out.append({'tag':tag,'meta':meta['meta'],'notes':decode(p,meta['duration'],th,act)})
            np.save(WORK/(tag+'-prob.npy'),p.astype(np.float16))
        (WORK/(split+'-predictions.json')).write_text(json.dumps(out),encoding='utf-8')


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--epochs',type=int,default=10);ap.add_argument('--resume-eval',action='store_true');ap.add_argument('--continue-training',action='store_true');args=ap.parse_args()
    torch.manual_seed(SEED);torch.set_num_threads(3);torch.backends.cudnn.benchmark=True;device=torch.device('cuda' if torch.cuda.is_available() else 'cpu');print('DEVICE',device,torch.cuda.get_device_name(0) if device.type=='cuda' else '',flush=True)
    if device.type!='cuda': raise RuntimeError('GPU required for this experiment')
    manifest=json.loads((WORK/'manifest.json').read_text());index=json.loads((WORK/'feature-index.json').read_text()) if (WORK/'feature-index.json').is_file() else prepare(manifest,device)
    print('FEATURES',{k:len(v) for k,v in index.items()},flush=True)
    if args.resume_eval:
        model=PitchNet().to(device);model.load_state_dict(torch.load(WORK/'best-pitchnet.pt',weights_only=True,map_location=device));model.eval()
    else:model=fit_model(index,device,args.epochs,args.continue_training)
    freeze(model,index,device)
if __name__=='__main__':main()
