"""Train/evaluate the expanded corpus with one runtime-compatible feature set.

Standard adapter is always the seed, irrespective of stress or source type.
Training includes the newly mixed source groups and a fixed replay of old
controlled/real development rows. Test sources are not loaded until policy
and model are frozen. Actual production separator output is a separate
validation/test category, not confused with simulated isolation.
"""
import json,hashlib,collections,time
from pathlib import Path
import numpy as np
import torch
from dettato import Dettato
from sklearn.ensemble import HistGradientBoostingClassifier
from transfer import Adapter
from tta import input_clip
from pitchnet import WORK,decode
from riffly.metal_adapter import merge_evidence
from multitrack_teacher import reference,raw_notes
from multitrack_event_verifier import (
    D as OLD,S,C,E,OUT as OLD_CACHE,maps_both,create_row,save_row,load_row,metric,predict,portable
)
from multitrack_event_fixed import probability

D=WORK/'expanded-pairs-v2';OUT=D/'event-verifier'
SEED=61219
CONDITIONS=('clean','mild','strong')

def capture(split,m,selection,pipe,heads,device,policy):
    for i,rec in enumerate(m['splits'][split]):
        folder=D/rec['path']
        for view in ('observed','isolated') if i in selection[split] else ('observed',):
            tag=f'{split}-{i:03d}-{view}';f=OUT/f'{tag}.json'
            if f.exists():yield load_row(f);continue
            path=folder/('observed.wav' if view=='observed' else 'isolated/guitar.wav')
            if not path.is_file():raise RuntimeError('Missing predeclared isolation output')
            ref,z=reference(folder);duration=z['duration'];x=input_clip(path)
            raw=raw_notes(pipe,path,duration)
            p,q=maps_both(pipe.transcriber,heads,x,device)
            p,q=[v.astype(np.float16).astype(np.float32) for v in (p,q)]
            r=dict(reference=ref,raw=raw,duration=duration)
            row=create_row(tag,'clean',r,p,q,x,policy)
            row.update(condition=rec['condition'] if view=='observed' else 'isolated',kind_source=rec['kind'],groups=rec['groups'],domain='new')
            save_row(row,f);print('expanded events',tag,len(row['pool']),int(row['y'].sum()),flush=True);yield row

def old_controlled(split):
    # Reuse old captured features for training only; evaluate every condition
    # with a single standard seed, exactly as runtime does.
    for f in sorted(OLD_CACHE.glob(f'{split}-*.json')):
        r=load_row(f);condition=r['condition']
        if split!='train' and condition!='clean':
            tag=r['tag'].rsplit('-',1)[0];case=tag+'-'+str(int(condition=='strong'))
            c=S/'cells';info=json.loads((c/f'{case}.json').read_text())
            p=np.load(c/f'{case}-v1.npy').astype(np.float32)
            q=np.load(c/f'{case}-new.npy').astype(np.float32)
            x=input_clip(S/'audio'/f'{case}.wav')
            r=create_row(f.stem,'clean',info,p,q,x,json.loads((S/'frozen.json').read_text())['policy'])
        r.update(condition='old-'+condition,domain='old')
        yield r

def real_rows(split,heldout):
    m=json.loads((E/'real-manifest-calibrated.json').read_text())
    for i,meta in enumerate(m.values()):
        actual='test' if meta['split']=='test' else 'validation' if meta['split']=='validation' or meta['artist']==heldout else 'train'
        if actual!=split:continue
        row=load_row(OLD_CACHE/f"real-{meta['split']}-{i:02}.json")
        row.update(domain='real',condition='real-'+meta['artist'],artist=meta['artist'])
        yield row

def fit(train,weights):
    new_w,old_w,real_w=weights
    rs=[r for r in train if len(r['y'])]
    new=[r for r in rs if r['domain']=='new'];old=[r for r in rs if r['domain']=='old'];real=[r for r in rs if r['domain']=='real']
    new_groups=collections.Counter(g for r in new for g in r['groups'])
    # Balance source contribution and actual isolation versus synthetic leakage.
    ncond=collections.Counter(r['condition'] for r in new)
    unnormalized=[(sum(1/new_groups[g] for g in r['groups'])/2)**.5 for r in new]
    totals=collections.defaultdict(float)
    for r,w in zip(new,unnormalized):totals[r['condition']]+=w
    totals_real=collections.Counter(r['artist'] for r in real)
    xs=[];ys=[];ws=[]
    for r,w in zip(new,unnormalized):
        weight=new_w/len(ncond)*w/totals[r['condition']]
        xs.append(r['X']);ys.append(r['y']);ws.append(np.full(len(r['y']),weight/len(r['y'])))
    for r in old:
        xs.append(r['X']);ys.append(r['y']);ws.append(np.full(len(r['y']),old_w/len(old)/len(r['y'])))
    for r in real:
        w=real_w/len(totals_real)/totals_real[r['artist']]
        xs.append(r['X']);ys.append(r['y']);ws.append(np.full(len(r['y']),w/len(r['y'])))
    x=np.concatenate(xs);y=np.concatenate(ys);w=np.concatenate(ws);w/=w.mean()
    model=HistGradientBoostingClassifier(max_iter=115,learning_rate=.065,max_leaf_nodes=15,min_samples_leaf=65,l2_regularization=6,early_stopping=False,random_state=SEED)
    model.fit(x,y,sample_weight=w);return model

def comparator(row,legacy,legacy_th):
    prob=probability(legacy,row['X'])
    return {'stable':metric(row,row['raw']),'standard':metric(row,row['v1']),'robust':metric(row,row['robust']),'verified':metric(row,predict(row,prob,legacy_th))}

def select(val,probs,comparisons):
    cats=sorted(set(r['condition'] for r in val))
    ids={c:[i for i,r in enumerate(val) if r['condition']==c] for c in cats}
    # Pick strongest *existing* profile per validation category, not per clip.
    references={c:max(('standard','robust','verified'),key=lambda k:float(np.mean([comparisons[i][k]['f1'] for i in ids[c]]))) for c in cats}
    rankings=[]
    for a in (.0,.05,.10,.15,.2,.3,.4):
        for b in (.30,.40,.50,.60,.70,.80,.90,1.1):
            z=[metric(r,predict(r,pr,(a,b))) for r,pr in zip(val,probs)]
            diffs={}
            valid=True
            for c,ix in ids.items():
                ref=references[c]
                f=float(np.mean([z[i]['f1']-comparisons[i][ref]['f1'] for i in ix]))
                precision_gate=sum(z[i]['hits'] for i in ix)>=.965*sum(comparisons[i][ref]['hits'] for i in ix)
                if f<-.018 or not precision_gate:valid=False;break
                diffs[c]=f
            if not valid:continue
            dd=[v for c,v in diffs.items() if c.startswith('real-')]
            old=[v for c,v in diffs.items() if c.startswith('old-')]
            ctr=[v for c,v in diffs.items() if c in CONDITIONS]
            score=.40*float(np.mean(dd))+.30*diffs['isolated']+.20*float(np.mean(ctr))+.10*float(np.mean(old))
            rankings.append((score,(a,b),diffs,references))
    return max(rankings,default=(-1.,(.15,.35),{},references),key=lambda x:x[0])

def main():
    OUT.mkdir(exist_ok=True);torch.set_num_threads(3)
    m=json.loads((D/'manifest.json').read_text());selection=json.loads((D/'isolation-selection.json').read_text())
    policy=json.loads((S/'frozen.json').read_text())['policy']
    real=json.loads((E/'real-manifest-calibrated.json').read_text())
    candidates=sorted({r['artist'] for r in real.values() if r['split']=='train'},key=lambda a:hashlib.sha256(('expanded-real-validation:'+a).encode()).hexdigest())
    heldout=candidates[0]
    print('development group split frozen; one additional real artist reserved',flush=True)
    legacy=json.loads((OLD_CACHE/'model.json').read_text());legacy_th=json.loads((OLD_CACHE/'frozen.json').read_text())['thresholds']
    pipe=Dettato.from_pretrained('cuda');device=torch.device('cuda');heads=[]
    for path in (WORK/'transfer-head.pt',S/'head.pt'):
        head=Adapter(pipe.transcriber.channels).to(device)
        head.load_state_dict(torch.load(path,weights_only=True,map_location=device));heads.append(head.eval())
    train=list(capture('train',m,selection,pipe,heads,device,policy))+list(old_controlled('train'))+list(real_rows('train',heldout))
    val=list(capture('validation',m,selection,pipe,heads,device,policy))+list(old_controlled('validation'))+list(real_rows('validation',heldout))
    print('expanded train/val candidates',sum(len(r['pool']) for r in train),sum(len(r['pool']) for r in val),flush=True)
    comp=[comparator(r,legacy,legacy_th) for r in val]
    opts=[]
    for weights in ((.6,.2,.2),(.45,.2,.35),(.7,.1,.2)):
        model=fit(train,weights)
        probs=[model.predict_proba(r['X'])[:,1] if len(r['X']) else np.empty(0) for r in val]
        selected=select(val,probs,comp)
        print('expanded VAL',weights,selected[0:3],flush=True);opts.append((selected,weights,model))
    selected,weights,model=max(opts,key=lambda x:x[0][0]);score,th,diffs,refs=selected
    config=dict(gain=score,thresholds=th,weights=weights,validation=diffs,validation_existing=refs)
    (OUT/'frozen.json').write_text(json.dumps(config,indent=2))
    (OUT/'model.json').write_text(json.dumps(portable(model),separators=(',',':')))
    print('FROZEN',config,flush=True)
    result=[]
    tests=list(capture('test',m,selection,pipe,heads,device,policy))+list(old_controlled('test'))+list(real_rows('test',heldout))
    # Additional recording was previously reserved for diagnostics; never train/choose with it.
    prospective=E/'prospective/event-candidates.json'
    if prospective.is_file():
        row=load_row(prospective);row.update(domain='real',condition='prospective');tests.append(row)
    for row in tests:
        z=dict(case=row['tag'],condition=row['condition'],kind_source=row.get('kind_source'),**comparator(row,legacy,legacy_th))
        pred=predict(row,model.predict_proba(row['X'])[:,1] if len(row['X']) else np.empty(0),th)
        z['expanded']=metric(row,pred);result.append(z)
        print('test',row['tag'],{k:round(z[k]['f1']*100,2) for k in ('standard','robust','verified','expanded')},flush=True)
    (OUT/'test.json').write_text(json.dumps(result,indent=2))
    cats=sorted(set(r['condition'] for r in result))
    for cond in cats+['real-commercial']:
        rs=[r for r in result if (r['condition'].startswith('real-') if cond=='real-commercial' else r['condition']==cond)]
        if rs:print('EXPANDED',cond,{k:round(float(np.mean([r[k]['f1'] for r in rs]))*100,3) for k in ('stable','standard','robust','verified','expanded')},flush=True)

if __name__=='__main__':main()
