"""Frozen Dettato representation adaptation for distorted guitar.

Train a bounded residual onset/frame head using only labeled local training
recordings. The backbone and all released weights remain untouched. Sampling
uses annotated positive cells, random negatives and hard model negatives.
"""
import argparse,json,math,time
from pathlib import Path
from fractions import Fraction
import numpy as np
import soundfile as sf
import torch
from torch import nn
import torch.nn.functional as F
from scipy.signal import resample_poly
from dettato.transcriber import Transcriber
from dettato.transcriber.frontend import PITCH_LO,N_KEYS,SR as DET_SR
from pitchnet import WORK,DATA,SR,STEP,LOW,HIGH,read,augment,mix,decode,validate,measure

SEED=7214

def as_audio(x):
    if SR!=DET_SR:
        ratio=Fraction(DET_SR,SR); x=resample_poly(x,ratio.numerator,ratio.denominator).astype(np.float32)
    return x.astype(np.float32)

def capture(engine,x):
    # The same frozen model, with the cheaper overlapping 4-second window stride.
    maps,taps=engine.run(as_audio(x),hop_frac=.5,batch=1,taps=('hidden',),buf_device='cpu')
    hidden=taps['hidden'].numpy(); base=np.stack([np.maximum(maps['onset'],maps['onset2']),np.maximum(maps['frame'],maps['frame2'])],axis=-1).astype(np.float32)
    if hidden.shape[:2]!=base.shape[:2]:raise RuntimeError('hidden/map shape mismatch')
    return hidden,np.log(np.clip(base,1e-4,1-1e-4)/(1-np.clip(base,1e-4,1-1e-4))).astype(np.float16)

def labels(notes,T,hop):
    y=np.zeros((T,N_KEYS,2),np.uint8)
    for n in notes:
        p=n['pitch']-PITCH_LO;a=round(n['start']/hop);b=round(n['end']/hop)
        if not (0<=p<N_KEYS and 0<=a<T):continue
        y[max(0,a-1):min(T,a+2),p,0]=1;y[a:min(T,max(a+1,b)),p,1]=1
    return y

def sample_cells(h,base,y,rng,max_cells=6500):
    h=h.reshape(-1,h.shape[-1]);base=base.reshape(-1,2);y=y.reshape(-1,2);rng=np.random.default_rng(rng.integers(0,2**32-1))
    positive=np.flatnonzero(y[:,0]>0);active=np.flatnonzero((y[:,1]>0)&(y[:,0]==0));hard=np.flatnonzero((y[:,0]==0)&(base[:,0]>-2));framehard=np.flatnonzero((y[:,1]==0)&(base[:,1]>-1));negative=np.flatnonzero((y[:,0]==0)&(y[:,1]==0))
    def pick(idx,n):return rng.choice(idx,size=min(len(idx),int(n)),replace=False) if len(idx) else np.empty(0,dtype=int)
    n=max(100,min(len(positive),1100));ids=np.unique(np.concatenate([pick(positive,n),pick(active,n*2),pick(hard,n*2),pick(framehard,n*1.5),pick(negative,n*1.5)]))
    if len(ids)>max_cells:
        positives=ids[y[ids,0]>0];rest=ids[y[ids,0]==0];ids=np.concatenate([positives,pick(rest,max_cells-len(positives))])
    return h[ids].copy(),base[ids].copy(),y[ids].copy()

class Adapter(nn.Module):
    def __init__(self,width):
        super().__init__();self.residual=nn.Sequential(nn.LayerNorm(width),nn.Linear(width,64),nn.SiLU(),nn.Dropout(.12),nn.Linear(64,2));nn.init.zeros_(self.residual[-1].weight);nn.init.zeros_(self.residual[-1].bias)
    def forward(self,h,b):
        delta=2.5*torch.tanh(self.residual(h));return b+delta,delta


def plan(manifest,rng):
    train=manifest['train'];elect=[r for r in train if r['instrument']=='electric'];acoustic=[r for r in train if r['instrument']!='electric']; rng.shuffle(acoustic)
    # All available electric recordings, with distorted copies. Keep clean
    # acoustic examples for regularization and add actual polyphonic mixtures.
    for i,r in enumerate(elect+acoustic[:32]):
        yield f'base-{i:03d}',r,False
    for i,r in enumerate(elect+acoustic[:12]):
        yield f'aug-{i:03d}',r,True
    for i in range(32):
        chosen=[];used=set()
        for k in range(2+(i%4==0)):
            pool=elect if k<2 else train;opts=[r for r in pool if r['group'] not in used];r=opts[int(rng.integers(len(opts)))];chosen.append(r);used.add(r['group'])
        yield f'mix-{i:03d}',chosen,True

def collect(engine,manifest):
    rng=np.random.default_rng(SEED);cache=WORK/'transfer-samples';cache.mkdir(exist_ok=True);rows={'train':[],'validation':[]}
    specs={'train':list(plan(manifest,rng)), 'validation':[(f'val-{i:03d}',r,False) for i,r in enumerate(manifest['validation'])]}
    for split,items in specs.items():
        started=time.monotonic()
        for i,(tag,row,aug) in enumerate(items):
            target=cache/(tag+'.npz');local=np.random.default_rng(SEED+i+1000*int(split=='validation'))
            if not target.is_file():
                if isinstance(row,list):x,n=mix(row,local)
                else:
                    x,n=read(row)
                    if aug:x,n=augment(x,n,local,force_drive=True)
                h,b=capture(engine,x);y=labels(n,h.shape[0],engine.hop);x0,b0,y0=sample_cells(h,b,y,local);np.savez(target,x=x0,b=b0,y=y0)
            rows[split].append(target)
            if (i+1)%10==0:print('transfer capture',split,i+1,'/',len(items),'seconds',round(time.monotonic()-started),flush=True)
    return rows

def stack(paths):
    out=[[],[],[]]
    for p in paths:
        with np.load(p) as d:
            for i,k in enumerate(('x','b','y')):out[i].append(d[k])
    return tuple(np.concatenate(x) for x in out)


def train_head(paths,device):
    xt,bt,yt=stack(paths['train']);xv,bv,yv=stack(paths['validation']);print('transfer samples',len(xt),len(xv),'hidden',xt.shape[1],flush=True)
    head=Adapter(xt.shape[1]).to(device);opt=torch.optim.AdamW(head.parameters(),lr=7e-4,weight_decay=.01);rng=np.random.default_rng(SEED);hist=[];best=float('inf')
    def loss(model,x,b,y):
        pred,delta=model(x,b);l=F.binary_cross_entropy_with_logits(pred,y,reduction='none');return l[:,0].mean()+.6*l[:,1].mean()+.012*delta.square().mean()
    for epoch in range(16):
        head.train();total=0.;steps=0
        for ids in np.array_split(rng.permutation(len(xt)),max(1,len(xt)//2048)):
            x=torch.from_numpy(xt[ids]).to(device).float();b=torch.from_numpy(bt[ids]).to(device).float();y=torch.from_numpy(yt[ids]).to(device).float();opt.zero_grad(set_to_none=True);l=loss(head,x,b,y);l.backward();opt.step();total+=float(l.detach());steps+=1
        head.eval();vals=[]
        with torch.no_grad():
            for a in range(0,len(xv),4096):
                z=slice(a,a+4096);vals.append(float(loss(head,torch.from_numpy(xv[z]).to(device).float(),torch.from_numpy(bv[z]).to(device).float(),torch.from_numpy(yv[z]).to(device).float())))
        val=float(np.mean(vals));hist.append({'epoch':epoch+1,'loss':total/steps,'val_loss':val});print('transfer train',hist[-1],flush=True)
        if val<best:
            best=val;torch.save({k:v.detach().cpu() for k,v in head.state_dict().items()},WORK/'transfer-head.pt')
        (WORK/'transfer-history.json').write_text(json.dumps(hist,indent=2))
    head.load_state_dict(torch.load(WORK/'transfer-head.pt',map_location=device,weights_only=True));head.eval();return head

@torch.no_grad()
def infer(engine,head,x,device):
    h,b=capture(engine,x);shape=b.shape;xx=h.reshape(-1,h.shape[-1]);bb=b.reshape(-1,2);out=[]
    for i in range(0,len(xx),16000):
        z=slice(i,i+16000);logits,_=head(torch.from_numpy(xx[z]).to(device).float(),torch.from_numpy(bb[z]).to(device).float());out.append(torch.sigmoid(logits).cpu().numpy())
    result=np.concatenate(out).reshape(shape).transpose(2,0,1)[:,:,LOW-PITCH_LO:HIGH-PITCH_LO+1];del h,b,xx,bb,out
    # Convert fixed Dettato hop to the shared evaluation grid, without using annotations.
    if abs(engine.hop-STEP)>.0001:
        old=np.arange(result.shape[1])*engine.hop;new=np.arange(max(1,math.ceil((len(x)/SR)/STEP)))*STEP;result=np.stack([np.stack([np.interp(new,old,ch[:,p]) for p in range(ch.shape[1])],axis=1) for ch in result]).astype(np.float32)
    return result

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--metal-only',action='store_true');args=ap.parse_args();torch.manual_seed(SEED);torch.set_num_threads(3);device=torch.device('cuda');manifest=json.loads((WORK/'manifest.json').read_text());engine=Transcriber.from_pretrained('cuda');print('DETTATO head adaptation',engine.channels,'channels / hop',engine.hop,flush=True)
    if args.metal_only:
        head=Adapter(engine.channels).to(device);head.load_state_dict(torch.load(WORK/'transfer-head.pt',weights_only=True,map_location=device));head.eval();frozen=json.loads((WORK/'transfer-frozen.json').read_text());out={}
        for p in sorted((DATA/'multi-metal').glob('*.stem.wav')):
            x,sr=sf.read(p,dtype='float32',always_2d=True);x=x.mean(1)
            if sr!=SR:
                q=Fraction(SR,sr);x=resample_poly(x,q.numerator,q.denominator).astype(np.float32)
            prob=infer(engine,head,x,device);name=p.name.removesuffix('.stem.wav');np.save(WORK/('transfer-'+name+'-prob.npy'),prob.astype(np.float16));out[name]=decode(prob,len(x)/SR,frozen['threshold'],frozen['active']);print('transfer metal',name,len(out[name]),flush=True)
        (WORK/'transfer-metal-predictions.json').write_text(json.dumps(out),encoding='utf-8');return
    paths=collect(engine,manifest);head=train_head(paths,device)
    rows=[]
    for i,row in enumerate(manifest['validation']):
        x,n=read(row);p=infer(engine,head,x,device);rows.append((f'validation-{i:03d}-base',{'notes':n,'duration':len(x)/SR,'meta':row},p));np.save(WORK/f'transfer-validation-{i:03d}-base-prob.npy',p.astype(np.float16))
        if (i+1)%10==0:print('transfer full validation',i+1,flush=True)
    ranked=[]
    for th in (.15,.25,.35,.45,.55,.65,.75):
      for act in (.20,.30,.40,.50):
        m=validate(rows,th,act);ranked.append((.6*m['all']['f1']+.4*m.get('electric',m['all'])['f1'],th,act,m))
    _,th,act,m=max(ranked,key=lambda z:z[0]);frozen={'threshold':th,'active':act,'validation':m};(WORK/'transfer-frozen.json').write_text(json.dumps(frozen,indent=2));print('TRANSFER FROZEN',json.dumps(frozen),flush=True)
    validation=[{'tag':tag,'meta':meta['meta'],'notes':decode(p,meta['duration'],th,act)} for tag,meta,p in rows];(WORK/'transfer-validation-predictions.json').write_text(json.dumps(validation));del rows
    result=[]
    for i,row in enumerate(manifest['test']):
        x,n=read(row);p=infer(engine,head,x,device);tag=f'test-{i:03d}-base';np.save(WORK/('transfer-'+tag+'-prob.npy'),p.astype(np.float16));result.append({'tag':tag,'meta':row,'notes':decode(p,len(x)/SR,th,act)})
        if (i+1)%10==0:print('transfer held-out',i+1,flush=True)
    (WORK/'transfer-test-predictions.json').write_text(json.dumps(result));print('TRANSFER HELDOUT DONE',flush=True)
if __name__=='__main__':main()
