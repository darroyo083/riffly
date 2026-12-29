"""Fine-tune the final Dettato refinement block on contiguous local activations.

Unlike the earlier per-cell residual heads, this adapts the pretrained
convolutional refinement layer itself (about 552k parameters). All earlier
layers are frozen, original weights remain unchanged, and the final layer
receives contiguous time/pitch context. Training uses authorized local audio,
exact controlled annotations and comparable regions of supplied real tabs.
"""
import json,math,time
from pathlib import Path
from fractions import Fraction
import numpy as np
import torch
from torch.nn import functional as F
from scipy.signal import resample_poly
from dettato.transcriber import Transcriber
from dettato.transcriber.frontend import SR as DET_SR,PITCH_LO,N_KEYS
from tta import input_clip
from pitchnet import WORK,DATA,SR,STEP,LOW,HIGH,decode
from multitrack_teacher import reference,metric
from riffly.metal_adapter import merge_evidence

D=WORK/'real-two-guitars'
S=D/'stress-teacher'
C=D/'teacher/cells'
E=WORK/'expanded'
OUT=D/'final-refine'
SEED=71923

def target(notes,origin,frames,hop,regions,duration):
    y=np.zeros((2,frames,N_KEYS),np.float32)
    times=origin+np.arange(frames)*hop
    valid=(times>=.25)&(times<duration-.10)
    if regions is not None:
        valid &= np.any(np.stack([(times>=a['start'])&(times<a['end']) for a in regions]),axis=0)
    for n in notes:
        p=int(n['pitch'])-PITCH_LO
        if not 0<=p<N_KEYS:continue
        a=round((float(n['start'])-origin)/hop);b=round((float(n['end'])-origin)/hop)
        if b<0 or a>=frames:continue
        if n.get('attack_observed',True):
            for dt,val in ((0,1.),(-1,.65),(1,.65),(-2,.15),(2,.15)):
                if 0<=a+dt<frames:y[0,a+dt,p]=max(y[0,a+dt,p],val)
        y[1,max(0,a):min(frames,max(a+1,b)),p]=1.
    valid[:12]=False;valid[-12:]=False
    return y,valid

def samples(x,center):
    # Direct 8-s input on the model's native sample-rate grid; zero-pad at
    # recording boundaries, matching its inference window layout.
    origin=round((center-4)*SR)/SR
    a=round(origin*SR);n=8*SR
    seg=np.zeros(n,np.float32);lo=max(0,a);hi=min(len(x),a+n)
    seg[lo-a:hi-a]=x[lo:hi]
    f=Fraction(DET_SR,SR)
    return resample_poly(seg,f.numerator,f.denominator).astype(np.float32),origin

def capture(engine,record,cache):
    path,notes,regions,center,real=record
    x=input_clip(path);audio,origin=samples(x,center);buf=[]
    def hook(module,args):buf.append(args[0].detach())
    h=engine.model.refine[-1].register_forward_pre_hook(hook)
    try:
        with torch.no_grad(),torch.autocast('cuda',dtype=torch.bfloat16):
            raw=engine.model(torch.from_numpy(audio)[None].to('cuda'))
    finally:h.remove()
    activation=buf[0];frames=activation.shape[2];left=frames//4;right=frames-left
    hidden=activation[0,:,left:right].cpu().half().numpy()
    logits=torch.stack([raw[k][0,left:right] for k in engine.model.head_names]).float().cpu().half().numpy()
    y,valid=target(notes,origin+left*engine.hop,right-left,engine.hop,regions,len(x)/SR)
    np.savez(cache,h=hidden,b=logits,y=y.astype(np.float16),valid=valid,real=np.array(real))

def plan(manifest,real_manifest,split):
    rng=np.random.default_rng(SEED+int(split=='validation'))
    for i,r in enumerate(manifest['splits'][split]):
        path=D/r['path'];ref,z=reference(path)
        # use both source annotations (including clipped sustains)
        notes=[n for t in z['tracks'] for n in t['notes']]
        for cond in ('clean','mild','strong'):
            a=path/'mix.wav' if cond=='clean' else S/'audio'/f'{split}-{i:03d}-{int(cond=="strong")}.wav'
            mid=float(rng.uniform(2,z['duration']-2))
            yield f'{split}-{i:03d}-{cond}',(a,notes,None,mid,False)
    for i,(name,meta) in enumerate(real_manifest.items()):
        if meta['split']!=split:continue
        ref=[n for reg in meta['regions'] for n in reg['reference']]
        path=DATA/'multi-metal'/f'{name}.stem.wav'
        spans=[(r['start'],r['end']) for r in meta['regions'] if r['end']-r['start']>=4.]
        if not spans:continue
        for j in range(5 if split=='train' else 6):
            a,b=spans[j%len(spans)];mid=a+(b-a)*float((j+1)/(7 if split=='validation' else 6))
            yield f'{split}-real-{i:02}-{j}',(path,ref,meta['regions'],mid,True)

def loss(model,head,h,b,y,valid,real):
    out=head(model(h))[:,:,:,:N_KEYS].float()
    old=b.float()
    order=(0,3,1,4) # onset voices, frame voices
    logits=torch.stack((torch.maximum(out[:,order[0]],out[:,order[1]]),torch.maximum(out[:,order[2]],out[:,order[3]])),1)
    prior=torch.stack((torch.maximum(old[:,0],old[:,3]),torch.maximum(old[:,1],old[:,4])),1).sigmoid()
    # Full supervision for exact mixtures; reduce weight of unmatched
    # confident predictions in partial real reference regions.
    weight=(.13+1.4*prior+3.0*y)
    weight=torch.where(real[:,None,None,None]&(y<.01)&(prior>.45),.13,weight)
    weight=weight*valid[:,None,:,None]
    ce=F.binary_cross_entropy_with_logits(logits,y,reduction='none')
    onset=(ce[:,0]*weight[:,0]).sum()/weight[:,0].sum().clamp_min(1)
    frame=(ce[:,1]*weight[:,1]).sum()/weight[:,1].sum().clamp_min(1)
    dist=F.binary_cross_entropy_with_logits(out,old.sigmoid(),reduction='none')
    dist=(dist*valid[:,None,:,None]).mean()
    return onset+.45*frame+.25*dist

def batch(path):
    with np.load(path) as a:
        return [torch.from_numpy(a[k][None]).to('cuda').float() for k in ('h','b','y')]+[torch.from_numpy(a['valid'][None]).to('cuda'),torch.from_numpy(a['real'].reshape(1)).to('cuda')]

def train(engine,files):
    block=engine.model.refine[-1];head=engine.model.head
    block.eval();head.eval()
    opt=torch.optim.AdamW(list(block.parameters())+list(head.parameters()),lr=1.5e-5,weight_decay=.015)
    rng=np.random.default_rng(SEED);best=1e9
    for epoch in range(5):
        losses=[]
        for path in rng.permutation(files['train']):
            h,b,y,valid,real=batch(path)
            opt.zero_grad(set_to_none=True)
            with torch.autocast('cuda',dtype=torch.bfloat16):l=loss(block,head,h,b,y,valid,real)
            l.backward();torch.nn.utils.clip_grad_norm_(list(block.parameters())+list(head.parameters()),1.0);opt.step()
            losses.append(float(l.detach()))
        v=[]
        with torch.no_grad(),torch.autocast('cuda',dtype=torch.bfloat16):
            for path in files['validation']:
                v.append(float(loss(block,head,*batch(path))))
        val=float(np.mean(v));print('refine epoch',epoch+1,round(float(np.mean(losses)),5),round(val,5),flush=True)
        if val<best:
            best=val;torch.save({'block':block.state_dict(),'head':head.state_dict()},OUT/'refined.pt')
    ck=torch.load(OUT/'refined.pt',weights_only=True,map_location='cuda');block.load_state_dict(ck['block']);head.load_state_dict(ck['head'])

def probs(engine,x):
    # Use the same fixed grid and local window overlap as the existing heads.
    frames=max(1,math.ceil(len(x)/SR/STEP));out=np.zeros((2,frames,HIGH-LOW+1),np.float32)
    for a in range(0,frames,1200):
        b=min(frames,a+1200);lo=max(0,a-120);hi=min(frames,b+120)
        seg=x[lo*round(SR*STEP):min(len(x),hi*round(SR*STEP))]
        f=Fraction(DET_SR,SR);audio=resample_poly(seg,f.numerator,f.denominator).astype(np.float32)
        m,_=engine.run(audio,hop_frac=.5,batch=1,taps=(),buf_device='cpu')
        p=np.stack((np.maximum(m['onset'],m['onset2']),np.maximum(m['frame'],m['frame2'])),axis=0)[:,:,LOW-PITCH_LO:HIGH-PITCH_LO+1]
        old=np.arange(p.shape[1])*engine.hop;new=np.arange(hi-lo)*STEP
        q=np.stack([np.stack([np.interp(new,old,ch[:,j]) for j in range(ch.shape[1])],1) for ch in p]).astype(np.float32)
        out[:,a:b,:]=q[:,a-lo:b-lo,:]
    return out.astype(np.float16).astype(np.float32)

def eval_rows(engine,m,real,split):
    stress_policy=json.loads((S/'frozen.json').read_text())['policy']
    for i,rec in enumerate(m['splits'][split]):
        for cond in ('clean','mild','strong'):
            tag=f'{split}-{i:03d}';case=tag if cond=='clean' else f'{tag}-{int(cond=="strong")}'
            cache=C if cond=='clean' else S/'cells'
            r=json.loads((cache/f'{case}.json').read_text())
            x=input_clip(D/rec['path']/'mix.wav' if cond=='clean' else S/'audio'/f'{case}.wav')
            p=np.load(cache/f'{case}-{"v1" if cond=="clean" else "new"}.npy').astype(np.float32)
            cfg=(.45,.5,.25,.65) if cond=='clean' else stress_policy
            baseline=merge_evidence(r['raw'],decode(p,r['duration'],*cfg[:2]),p,*cfg[2:])[0]
            dst=OUT/f'{tag}-{cond}-prob.npy'
            if not dst.exists():np.save(dst,probs(engine,x).astype(np.float16))
            q=np.load(dst).astype(np.float32)
            yield (tag+'-'+cond,cond,r,q,baseline,None)
    for i,(name,meta) in enumerate(real.items()):
        if meta['split']!=split:continue
        tag=f'real-{split}-{i:02}';d=json.loads((E/'mix-verifier'/f'{name}-events.json').read_text())
        x=input_clip(DATA/'multi-metal'/f'{name}.stem.wav');raw=json.loads((DATA/'multi-metal'/f'{name}.raw.json').read_text())
        r={'reference':d['reference'],'raw':raw,'duration':len(x)/SR}
        dst=OUT/f'{tag}-prob.npy'
        if not dst.exists():np.save(dst,probs(engine,x).astype(np.float16))
        q=np.load(dst).astype(np.float32)
        yield (tag,'real',r,q,d['prior'],meta['regions'])

def score(row,notes):
    _,cond,r,q,b,regions=row
    if regions is None:return metric(r,notes)
    inside=lambda n:any(z['start']<=n['start']<z['end'] for z in regions)
    from expanded_capture import pair
    ref=r['reference'];ns=[n for n in notes if inside(n)];h=len(pair(ref,ns))
    return dict(hits=h,reference=len(ref),predicted=len(ns),f1=2*h/max(1,len(ref)+len(ns)))

def main():
    OUT.mkdir(exist_ok=True);torch.manual_seed(SEED);torch.set_num_threads(3)
    m=json.loads((D/'manifest.json').read_text());real=json.loads((E/'real-manifest-calibrated.json').read_text())
    engine=Transcriber.from_pretrained('cuda');files={}
    for split in ('train','validation'):
        files[split]=[]
        for i,(tag,r) in enumerate(plan(m,real,split)):
            f=OUT/f'{tag}-activation.npz'
            if not f.exists():capture(engine,r,f)
            files[split].append(f)
            if (i+1)%10==0:print('activation',split,i+1,flush=True)
    train(engine,files)
    val=list(eval_rows(engine,m,real,'validation'));base=[score(r,r[4]) for r in val];rank=[]
    for a in (.25,.35,.45,.55):
        for b in (.35,.5):
            alt=[decode(r[3],r[2]['duration'],a,b) for r in val]
            for prune in (.0,.2,.3,.4):
                for add in (.45,.65,.85,1.1):
                    z=[score(r,merge_evidence(r[2]['raw'],n,r[3],prune,add)[0]) for r,n in zip(val,alt)]
                    ds={c:float(np.mean([x['f1']-y['f1'] for r,x,y in zip(val,z,base) if r[1]==c])) for c in ('clean','mild','strong','real')}
                    if min(ds.values())<-.01:continue
                    if any(sum(x['hits'] for r,x in zip(val,z) if r[1]==c)<.97*sum(y['hits'] for r,y in zip(val,base) if r[1]==c) for c in ds):continue
                    rank.append((.55*ds['real']+.15*sum(ds[c] for c in ('clean','mild','strong')),(a,b,prune,add),ds))
    best=max(rank,default=(0.,(.45,.5,.25,.65),{}),key=lambda z:z[0])
    (OUT/'frozen.json').write_text(json.dumps({'selection':best},indent=2));print('REFINE FROZEN',best,flush=True)
    result=[]
    for row in eval_rows(engine,m,real,'test'):
        tag,cond,r,q,base,_=row;a,b,pr,ad=best[1]
        n=merge_evidence(r['raw'],decode(q,r['duration'],a,b),q,pr,ad)[0]
        z=dict(case=tag,condition=cond,base=score(row,base),refined=score(row,n))
        result.append(z);print('refine test',tag,round(z['base']['f1']*100,2),round(z['refined']['f1']*100,2),flush=True)
    (OUT/'test.json').write_text(json.dumps(result,indent=2))
    for cond in ('clean','mild','strong','real'):
        rs=[r for r in result if r['condition']==cond]
        print('REFINE',cond,{k:round(float(np.mean([r[k]['f1'] for r in rs]))*100,3) for k in ('base','refined')},flush=True)

if __name__=='__main__':main()
