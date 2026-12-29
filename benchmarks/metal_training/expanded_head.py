"""Fine-tune a bounded Dettato residual head on aligned local real recordings.
Use existing clean/distorted training cells as rehearsal. No test artist is
used for training, early stopping or threshold selection.
"""
import json,sys,math,time
from pathlib import Path
import numpy as np
import torch
from torch import nn
import torch.nn.functional as F
from dettato.transcriber import Transcriber
from transfer import Adapter,infer
from tta import input_clip
from pitchnet import WORK,DATA,SR,STEP,decode
from riffly.metal_adapter import merge_evidence
from expanded_capture import pair
D=WORK/'expanded';SEED=6419

def stack(paths):
    rows=[[],[],[]]
    for path in paths:
        d=np.load(path)
        for k,r in zip(('x','b','y'),rows):r.append(d[k])
    return tuple(np.concatenate(a) for a in rows)

def train(manifest,device):
    real=[D/f'{name}-cells.npz' for name,r in manifest.items() if r['split']=='train']
    validation=[D/f'{name}-cells.npz' for name,r in manifest.items() if r['split']=='validation']
    rehearsal=sorted(p for p in (WORK/'transfer-samples').glob('*.npz') if not p.name.startswith('val-'))
    xt,bt,yt=stack(real);xr,br,yr=stack(rehearsal);xv,bv,yv=stack(validation)
    print('head real cells',len(xt),'rehearsal',len(xr),'validation',len(xv),flush=True)
    head=Adapter(xt.shape[1]).to(device);head.load_state_dict(torch.load(WORK/'transfer-head.pt',weights_only=True,map_location=device));opt=torch.optim.AdamW(head.parameters(),lr=2.5e-4,weight_decay=.015);rng=np.random.default_rng(SEED);best=float('inf')
    def tensors(xs,idx):return [torch.from_numpy(a[idx]).to(device).float() for a in xs]
    def loss(model,x,b,y):
        pred,d=model(x,b);l=F.binary_cross_entropy_with_logits(pred,y,reduction='none');return l[:,0].mean()+.35*l[:,1].mean()+.018*d.square().mean()
    for epoch in range(12):
        head.train()
        for ids in np.array_split(rng.permutation(len(xt)),max(1,len(xt)//1024)):
            ri=rng.integers(0,len(xr),max(256,len(ids)//2));real_data=tensors((xt,bt,yt),ids);replay_data=tensors((xr,br,yr),ri)
            opt.zero_grad(set_to_none=True);l=.70*loss(head,*real_data)+.30*loss(head,*replay_data);l.backward();torch.nn.utils.clip_grad_norm_(head.parameters(),2);opt.step()
        head.eval()
        with torch.no_grad():val=float(np.mean([float(loss(head,*tensors((xv,bv,yv),ids))) for ids in np.array_split(np.arange(len(xv)),max(1,len(xv)//4096))]))
        print('expanded head epoch',epoch+1,round(val,5),flush=True)
        if val<best:
            best=val;torch.save({k:v.detach().cpu() for k,v in head.state_dict().items()},D/'expanded-head.pt')
    head.load_state_dict(torch.load(D/'expanded-head.pt',weights_only=True,map_location=device));head.eval();return head

def model_maps(engine,head,x,device):
    # Bound hidden memory; stitch overlapping windows in their original
    # time coordinates. Each core uses a 1.2-second context on either side.
    frames=max(1,math.ceil(len(x)/SR/STEP));out=np.zeros((2,frames,64),np.float32)
    width=1200;pad=120
    for a in range(0,frames,width):
        b=min(frames,a+width);lo=max(0,a-pad);hi=min(frames,b+pad)
        # STEP is integer samples / SR.
        sample=round(STEP*SR);y=x[lo*sample:min(len(x),hi*sample)]
        p=infer(engine,head,y,device)
        out[:,a:b,:]=p[:,a-lo:a-lo+b-a,:]
    return out

def metrics(ref,notes,odd=False):
    if odd:ref=[n for n in ref if n['pitch']%2==1];notes=[n for n in notes if n['pitch']%2==1]
    h=len(pair(ref,notes));return {'hits':h,'reference':len(ref),'predicted':len(notes),'f1':2*h/max(1,len(ref)+len(notes))}

def subset(notes,regions):return [n for n in notes if any(r['start']<=n['start']<r['end'] for r in regions)]

def row(name,manifest,engine,head,device):
    r=manifest[name];d=json.loads((D/f'{name}-events.json').read_text(encoding='utf8'));pfile=D/f'{name}-new-head-prob.npy'
    if pfile.exists():p=np.load(pfile).astype(np.float32)
    else:
        x=input_clip(DATA/'multi-metal'/f'{name}.stem.wav');p=model_maps(engine,head,x,device);np.save(pfile,p.astype(np.float16))
    raw=json.loads((DATA/'multi-metal'/f'{name}.raw.json').read_text(encoding='utf-8-sig'))
    return r,d,p,raw

def evaluate(r,d,p,raw,policy):
    th,active,pr,add=policy;pred,_=merge_evidence(raw,decode(p,p.shape[1]*STEP,th,active),p,pr,add)
    return subset(pred,r['regions'])

def main():
    torch.set_num_threads(3);torch.manual_seed(SEED);device=torch.device('cuda');manifest=json.loads((D/'real-manifest.json').read_text(encoding='utf8'))
    if any(not (D/f'{name}-events.npz').exists() for name in manifest):
        from expanded_capture import main as capture_missing
        capture_missing()
    head=train(manifest,device);engine=Transcriber.from_pretrained('cuda')
    val=[row(name,manifest,engine,head,device) for name,r in manifest.items() if r['split']=='validation']
    rank=[]
    baseline_hits=[metrics(d["reference"],d["prior"])["hits"] for r,d,q,raw in val]
    for th,active in [(a,b) for a in (.25,.35,.45,.55,.65) for b in (.3,.4,.5)]:
        alternatives=[decode(q,q.shape[1]*STEP,th,active) for r,d,q,raw in val]
        for pr,add in [(a,b) for a in (.0,.1,.2,.3,.4,.5) for b in (.45,.55,.65,.75,.9,1.1)]:
            p=(th,active,pr,add);ms=[metrics(d["reference"],subset(merge_evidence(raw,alt,q,pr,add)[0],r["regions"])) for (r,d,q,raw),alt in zip(val,alternatives)]
            if any(m["hits"]<.98*h for m,h in zip(ms,baseline_hits)):continue
            rank.append((float(np.mean([m['f1'] for m in ms])),p))
    score,policy=max(rank,key=lambda q:q[0]);frozen={'validation_f1':score,'policy':policy};(D/'expanded-head-frozen.json').write_text(json.dumps(frozen,indent=2));print('HEAD FROZEN',frozen,flush=True)
    result={}
    for name,r in manifest.items():
        if r['split']=='train':continue
        rr,d,p,raw=row(name,manifest,engine,head,device);new=evaluate(rr,d,p,raw,policy)
        z={k:{'all':metrics(d['reference'],n),'odd':metrics(d['reference'],n,True)} for k,n in [('stable',d['raw']),('v1',d['prior']),('head',new)]}
        result[name]={'split':r['split'],'artist':r['artist'],'metrics':z};print('head',r['split'],name,{k:round(v['all']['f1']*100,2) for k,v in z.items()},'odd',{k:round(v['odd']['f1']*100,2) for k,v in z.items()},flush=True)
        (D/'expanded-head-test.json').write_text(json.dumps(result,indent=2))
    new=[v['metrics'] for v in result.values() if v['artist']=='rata'];print('HEAD NEW ARTIST MACRO',{k:round(np.mean([v[k]['all']['f1'] for v in new])*100,2) for k in ('stable','v1','head')},flush=True)
if __name__=='__main__':main()
