"""Fine-tune a copy of the robust residual head with local electrical attacks.

The P1 source is development-only; no P1 chord evaluation is opened. Replays
old training cells to limit forgetting, and measures the frozen prior and
new head on development recordings only. A candidate is not deployed by
this script. No external audio or model downloads.
"""
from bisect import bisect_left,bisect_right,insort
from collections import defaultdict
from pathlib import Path
import hashlib
import json
import sys
import numpy as np
import torch
from torch.nn import functional as F
from dettato import Dettato
from dettato.transcriber.frontend import PITCH_LO,N_KEYS
from transfer import Adapter,capture,sample_cells,infer
from multitrack_teacher import target
from multitrack_event_verifier import S,OUT as OLD_CACHE,E
from expanded_head import model_maps
from pitchnet import WORK,DATA,SR,decode
from tta import input_clip
from riffly.metal_adapter import support
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from contextual_event_ranker import read_split,baseline,metric

SEED=19231
OUT=WORK/'p1-residual-head'


def soft_targets(meta,T,hop):
    # The pickup MIDI can lag the audio attack by several ms. Keep supplied
    # timestamps central, soften neighboring labels; no score-derived timing
    # enters validation or inference.
    y=target(meta,T,hop).astype(np.float32)
    for track in meta['tracks']:
        for n in track['notes']:
            if not n['attack_observed']:continue
            p=int(n['pitch'])-PITCH_LO;i=round(n['start']/hop)
            if 0<=p<N_KEYS:
                for dt,w in ((-4,.15),(-3,.35),(-2,.65),(2,.35),(3,.15)):
                    if 0<=i+dt<T:y[i+dt,p,0]=max(y[i+dt,p,0],w)
    return y


def capture_p1(engine):
    cache=OUT/'cells';cache.mkdir(exist_ok=True)
    groups=('p1-technique-dense','p1-technique-backed','p1-technique-original')
    for group in groups:
        root=WORK/group;manifest=json.loads((root/'manifest.json').read_text());assert manifest['performer']=='guitar-techs-p1'
        rows=manifest['clips']
        indices=list(range(len(rows))) if group=='p1-technique-dense' else list(range(0,len(rows),2))
        for i in indices:
            fr=cache/f'{group}-{i:03d}.npz'
            if fr.exists():continue
            row=rows[i];folder=root/row['path'];meta=json.loads((folder/'reference.json').read_text());assert meta['split']=='train' and meta['source_group']=='guitar-techs-p1'
            path=folder/('isolated/guitar.wav' if row['condition']=='actual-isolation' else 'mix.wav')
            x=input_clip(path);h,b=capture(engine,x);y=soft_targets(meta,h.shape[0],engine.hop)
            rng=np.random.default_rng(SEED+i);xx,bb,yy=sample_cells(h,b,y,rng,max_cells=6500)
            np.savez(fr,x=xx.astype(np.float16),b=bb,y=yy.astype(np.float16));print('new activation',group,i+1,len(yy),flush=True)
    return sorted(cache.glob('*.npz'))


def sample_files(paths,limit,rng):
    data=[[],[],[]]
    for p in paths:
        with np.load(p) as z:
            n=len(z['y']);idx=rng.choice(n,min(limit,n),replace=False)
            for ls,k in zip(data,('x','b','y')):ls.append(z[k][idx])
    return tuple(np.concatenate(a) for a in data)


def fit(engine,paths,device):
    rng=np.random.default_rng(SEED);torch.manual_seed(SEED)
    old_real=json.loads((E/'real-manifest-calibrated.json').read_text())
    heldout=sorted({r['artist'] for r in old_real.values() if r['split']=='train'},key=lambda a:hashlib.sha256(('expanded-real-validation:'+a).encode()).hexdigest())[0]
    rpaths=[WORK/'expanded'/f'{name}-cells.npz' for name,r in old_real.items() if r['split']=='train' and r['artist']!=heldout]
    replay=sorted((S/'cells').glob('train-*.npz'))[::2]+sorted((S.parent/'teacher/cells').glob('train-*.npz'))+rpaths
    val=sorted((S/'cells').glob('validation-*.npz'))
    new=sample_files(paths,4000,rng);old=sample_files(replay,1600,rng);valid=sample_files(val,1600,rng)
    print('head cells train new/replay, old validation:',len(new[0]),len(old[0]),len(valid[0]),flush=True)
    frozen=Adapter(engine.channels).to(device);frozen.load_state_dict(torch.load(S/'head.pt',weights_only=True,map_location=device));frozen.eval()
    model=Adapter(engine.channels).to(device);model.load_state_dict(frozen.state_dict());optimizer=torch.optim.AdamW(model.parameters(),lr=9e-5,weight_decay=.012)
    def tensors(data,ids):return [torch.from_numpy(a[ids]).to(device).float() for a in data]
    def loss(model,x,b,y,replay=False):
        z,d=model(x,b);l=F.binary_cross_entropy_with_logits(z,y,reduction='none');v=l[:,0].mean()+.30*l[:,1].mean()+.012*d.square().mean()
        if replay:
            with torch.no_grad():prior,_=frozen(x,b)
            v+=.15*F.mse_loss(z,prior)
        return v
    def validation(model):
        model.eval()
        with torch.no_grad():return float(np.mean([float(loss(model,*tensors(valid,i))) for i in np.array_split(np.arange(len(valid[0])),max(1,len(valid[0])//4096))]))
    baseline_loss=validation(frozen);best=1e9;history=[]
    for ep in range(6):
        model.train()
        for _ in range(120):
            a=rng.integers(0,len(new[0]),1024);b=rng.integers(0,len(old[0]),2048)
            value=.27*loss(model,*tensors(new,a))+.73*loss(model,*tensors(old,b),replay=True)
            optimizer.zero_grad(set_to_none=True);value.backward();torch.nn.utils.clip_grad_norm_(model.parameters(),2);optimizer.step()
        v=validation(model);history.append(v);print('head epoch',ep+1,'validation',v,'prior',baseline_loss,flush=True)
        if v<best:
            best=v;torch.save({k:v.detach().cpu() for k,v in model.state_dict().items()},OUT/'candidate.pt')
    (OUT/'history.json').write_text(json.dumps({'prior_loss':baseline_loss,'losses':history}));model.load_state_dict(torch.load(OUT/'candidate.pt',weights_only=True,map_location=device));model.eval();return model


def validation_records(engine,head,device):
    new=WORK/'expanded-pairs-v2';manifest=json.loads((new/'manifest.json').read_text());m=json.loads((E/'real-manifest-calibrated.json').read_text());byindex=list(m.items());cache=OUT/'validation-maps';cache.mkdir(exist_ok=True)
    for r in read_split(WORK,'validation',exclude_p1=True):
        if r['domain']=='new':
            parts=r['tag'].split('-');folder=new/manifest['splits']['validation'][int(parts[1])]['path'];path=folder/('isolated/guitar.wav' if parts[-1]=='isolated' else 'observed.wav')
            regions=None
        elif r['domain']=='real':
            idx=int(r['tag'].split('-')[-1]);name,meta=byindex[idx];path=DATA/'multi-metal'/f'{name}.stem.wav';regions=meta['regions']
        else:continue
        f=cache/f"{r['tag']}.npy";x=input_clip(path);duration=len(x)/SR
        if f.exists():p=np.load(f).astype(np.float32)
        else:
            p=model_maps(engine,head,x,device) if duration>30 else infer(engine,head,x,device);np.save(f,p.astype(np.float16));p=p.astype(np.float16).astype(np.float32)
        r.update(prob=p,duration=duration,regions=regions);print('head validation maps',r['tag'],flush=True);yield r


def propose(row,prune,add,gap):
    p=row['prob'];by=defaultdict(list);out=[]
    for n in row['robust']:
        o,f=support(p,n)
        if not prune or o>=prune or f>=prune:out.append(n)
        by[n['pitch']].append(n['start'])
    for ts in by.values():ts.sort()
    for n in sorted(row['alternatives'],key=lambda n:-n.get('confidence',0)):
        t=n['start'];ts=by[n['pitch']];o,f=support(p,n)
        if n.get('confidence',0)<add or f<.5 or n['end']-t<.027:continue
        if bisect_right(ts,t+gap)>bisect_left(ts,t-gap):continue
        insort(ts,t);out.append(n)
    return out


def main():
    OUT.mkdir(exist_ok=True);torch.set_num_threads(3);device=torch.device('cuda')
    pipe=Dettato.from_pretrained('cuda');engine=pipe.transcriber;paths=capture_p1(engine);head=fit(engine,paths,device)
    rows=list(validation_records(engine,head,device));legacy=json.loads((OLD_CACHE/'model.json').read_text());thresholds=json.loads((OLD_CACHE/'frozen.json').read_text())['thresholds'];base=[baseline(r,legacy,thresholds) for r in rows]
    cats=sorted({r['condition'] for r in rows});ix={c:[i for i,r in enumerate(rows) if r['condition']==c] for c in cats}
    best={c:max(('standard','robust','verified'),key=lambda k:float(np.mean([base[i][k]['f1'] for i in ix[c]]))) for c in cats}
    rankings=[]
    # Two fixed decoder settings, selecting by validation only, with the
    # same acoustic thresholds irrespective of category or artist.
    for onset,active in ((.35,.35),(.45,.5)):
        for r in rows:
            alt=decode(r['prob'],r['duration'],onset,active,min_gap=.035)
            inside=(lambda n:.25<=n['start']<r['duration']-.10) if r['regions'] is None else (lambda n:any(z['start']<=n['start']<z['end'] for z in r['regions']))
            r['alternatives']=[n for n in alt if inside(n)]
        for prune in (0.,.05,.10,.20):
            for add in (.45,.55,.65,.75,.85,1.1):
                for gap in (.035,.07):
                    seq=[metric(r,propose(r,prune,add,gap)) for r in rows]
                    diffs={c:float(np.mean([seq[i]['f1']-base[i][best[c]]['f1'] for i in ix[c]])) for c in cats}
                    real=[v for c,v in diffs.items() if c.startswith('real-')];ctr=[v for c,v in diffs.items() if c in ('clean','mild','strong')]
                    gain=.45*np.mean(real)+.30*diffs['isolated']+.25*np.mean(ctr)
                    valid=min(diffs.values())>=-.015 and all(sum(seq[i]['hits'] for i in ix[c])>=.97*sum(base[i][best[c]]['hits'] for i in ix[c]) for c in cats)
                    eligible=bool(valid and gain>=.01 and min(real)>=0)
                    rankings.append(dict(gain=float(gain),valid=bool(valid),eligible=eligible,params=[onset,active,prune,add,gap],deltas=diffs,baseline=best))
    result=max(rankings,key=lambda z:(z['eligible'],z['valid'],z['gain']));result.update(test_opened=False,production_changed=False)
    (OUT/'validation.json').write_text(json.dumps(result,indent=2));print('HEAD FROZEN',json.dumps(result),flush=True)


if __name__=='__main__':main()
