"""Replay the frozen event verifier using one fixed standard baseline on every clip.
The train/validation-selected model and thresholds are loaded unchanged.
No test results influence the model or thresholds.
"""
import json
from pathlib import Path
import numpy as np
from multitrack_event_verifier import (
    D,S,OUT,CONDITIONS,load_row,create_row,metric,predict
)
from tta import input_clip


def probability(model,x):
    scores=np.full(len(x),float(model['bias']),np.float64)
    for tree in model['trees']:
        nodes=np.asarray(tree)
        at=np.zeros(len(x),np.int32)
        while True:
            active=nodes[at,5]==0
            if not active.any():break
            i=np.flatnonzero(active)
            n=nodes[at[i]]
            v=x[i,n[:,1].astype(int)]
            left=np.where(np.isnan(v),n[:,6].astype(bool),v<=n[:,2])
            at[i]=np.where(left,n[:,3],n[:,4]).astype(int)
        scores+=nodes[at,0]
    return 1/(1+np.exp(-np.clip(scores,-35,35)))


def main():
    cfg=json.loads((OUT/'frozen.json').read_text())
    model=json.loads((OUT/'model.json').read_text())
    policy=json.loads((S/'frozen.json').read_text())['policy']
    result={}
    for split in ('validation','test'):
        records=[]
        for path in sorted(OUT.glob(f'{split}-*.json')):
            orig=load_row(path)
            condition=orig['condition']
            if condition=='clean':row=orig
            else:
                case=orig['tag'].rsplit('-',1)[0]+'-'+str(int(condition=='strong'))
                cache=S/'cells'
                r=json.loads((cache/f'{case}.json').read_text())
                p=np.load(cache/f'{case}-v1.npy').astype(np.float32)
                q=np.load(cache/f'{case}-new.npy').astype(np.float32)
                x=input_clip(S/'audio'/f'{case}.wav')
                # The 'clean' flag means the standard adapter is the baseline;
                # no information about the corruption enters feature extraction.
                row=create_row(orig['tag'],'clean',r,p,q,x,policy)
            final=predict(row,probability(model,row['X']),cfg['thresholds'])
            records.append(dict(case=orig['tag'],condition=condition,stable=metric(row,row['raw']),standard=metric(row,row['v1']),robust=metric(row,row['robust']),verified=metric(row,final)))
        for path in sorted(OUT.glob(f'real-{split}-*.json')):
            row=load_row(path)
            final=predict(row,probability(model,row['X']),cfg['thresholds'])
            records.append(dict(case=row['tag'],condition='real',stable=metric(row,row['raw']),standard=metric(row,row['v1']),robust=metric(row,row['robust']),verified=metric(row,final)))
        result[split]=records
        for cond in (*CONDITIONS,'real'):
            subset=[r for r in records if r['condition']==cond]
            print(split,cond,{k:round(float(np.mean([r[k]['f1'] for r in subset]))*100,3) for k in ('stable','standard','robust','verified')},flush=True)
    (OUT/'fixed-standard-test.json').write_text(json.dumps(result,indent=2))

if __name__=='__main__':main()
