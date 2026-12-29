"""Use frozen last-layer maps as an independent vote, never replace the base.

Choose blend and conservative attack policy on the development validation
only. Read reserved test maps after saving the frozen decision. Any policy
must retain the strength of the previously selected standard/robust heads.
"""
import json
from pathlib import Path
import numpy as np
from pitchnet import WORK,DATA,SR,decode
from riffly.metal_adapter import merge_evidence
from multitrack_final_refine import D,S,C,E,OUT as SRC,score
OUT=SRC/'fusion'
CONDITIONS=('clean','mild','strong','real')

def rows(m,real,split):
    sp=json.loads((S/'frozen.json').read_text())['policy']
    for i,rec in enumerate(m['splits'][split]):
        for cond in CONDITIONS[:-1]:
            tag=f'{split}-{i:03d}';case=tag if cond=='clean' else f'{tag}-{int(cond=="strong")}'
            cache=C if cond=='clean' else S/'cells'
            r=json.loads((cache/f'{case}.json').read_text())
            p=np.load(cache/f'{case}-{"v1" if cond=="clean" else "new"}.npy').astype(np.float32)
            cfg=(.45,.5,.25,.65) if cond=='clean' else sp
            base=merge_evidence(r['raw'],decode(p,r['duration'],*cfg[:2]),p,*cfg[2:])[0]
            q=np.load(SRC/f'{tag}-{cond}-prob.npy').astype(np.float32)
            n=min(p.shape[1],q.shape[1]);yield (tag+'-'+cond,cond,r,q[:,:n],base,None),p[:,:n]
    for i,(name,meta) in enumerate(real.items()):
        if meta['split']!=split:continue
        tag=f'real-{split}-{i:02}';d=json.loads((E/'mix-verifier'/f'{name}-events.json').read_text())
        raw=json.loads((DATA/'multi-metal'/f'{name}.raw.json').read_text())
        q=np.load(SRC/f'{tag}-prob.npy').astype(np.float32)
        p=np.load(E/'mix-maps'/f'{name}-stem.npy').astype(np.float32)
        n=min(p.shape[1],q.shape[1]);r={'reference':d['reference'],'raw':raw,'duration':n*(220/22050)}
        yield (tag,'real',r,q[:,:n],d['prior'],meta['regions']),p[:,:n]

def combine(p,q,mode,w):
    if mode=='max':return np.maximum(p,w*q)
    if mode=='mean':return (1-w)*p+w*q
    return np.sqrt(np.maximum(0,p*q))

def main():
    OUT.mkdir(exist_ok=True)
    m=json.loads((D/'manifest.json').read_text());real=json.loads((E/'real-manifest-calibrated.json').read_text())
    val=list(rows(m,real,'validation'));base=[score(r,r[4]) for r,p in val];rank=[]
    for mode,w in [('max',.5),('max',.75),('max',1.),('mean',.2),('mean',.4),('mean',.6),('geo',.5)]:
        zz=[combine(p,r[3],mode,w) for r,p in val]
        for a,b in ((.25,.35),(.35,.5),(.45,.5)):
            alternatives=[decode(q,r[2]['duration'],a,b) for (r,p),q in zip(val,zz)]
            for prune in (0.,.1,.2,.3):
                for add in (.45,.55,.65,.75,.9,1.1):
                    z=[score(r,merge_evidence(r[4],n,q,prune,add)[0]) for (r,p),n,q in zip(val,alternatives,zz)]
                    ds={c:float(np.mean([x['f1']-y['f1'] for (r,p),x,y in zip(val,z,base) if r[1]==c])) for c in CONDITIONS}
                    if min(ds.values())<-.0075:continue
                    if any(sum(x['hits'] for (r,p),x in zip(val,z) if r[1]==c)<.985*sum(y['hits'] for (r,p),y in zip(val,base) if r[1]==c) for c in CONDITIONS):continue
                    rank.append((.7*ds['real']+.1*sum(ds[c] for c in CONDITIONS[:-1]),(mode,w,a,b,prune,add),ds))
    best=max(rank,default=(0.,('max',0.,.45,.5,0.,1.1),{}),key=lambda z:z[0])
    if best[0]<=0:best=(0.,('max',0.,.45,.5,0.,1.1),{})
    (OUT/'frozen.json').write_text(json.dumps({'selection':best},indent=2));print('FUSION FROZEN',best,flush=True)
    result=[]
    mode,w,a,b,pr,ad=best[1]
    for row,p in rows(m,real,'test'):
        q=combine(p,row[3],mode,w);out=merge_evidence(row[4],decode(q,row[2]['duration'],a,b),q,pr,ad)[0]
        z=dict(case=row[0],condition=row[1],base=score(row,row[4]),fusion=score(row,out));result.append(z)
        print('fusion test',row[0],round(z['base']['f1']*100,2),round(z['fusion']['f1']*100,2),flush=True)
    (OUT/'test.json').write_text(json.dumps(result,indent=2))
    for cond in CONDITIONS:
        rs=[r for r in result if r['condition']==cond]
        print('FUSION',cond,{k:round(float(np.mean([r[k]['f1'] for r in rs]))*100,3) for k in ('base','fusion')},flush=True)

if __name__=='__main__':main()
