"""Partial-reference-aware event learning with exact controlled replay.

Real tabs can omit guitars and candidate hypotheses near the same attack can be
ambiguous. Downweight uncertain negative labels rather than treating every
unmatched real candidate as false. Exact controlled mixtures retain full
supervision. Artist-disjoint calibration precedes held-out real evaluation.
"""
import json
from bisect import bisect_left,bisect_right
from collections import defaultdict
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from multitrack_real_conservative import E,CACHE,rows,modify,select,metric
from multitrack_event_verifier import load_row
OUT=CACHE.parent/'real-partial-labels'
SEED=4111

def reliability(row,partial):
    y=row['y'];w=np.ones(len(y),np.float32)
    if not partial or row['condition']!='real':return w
    refs=defaultdict(list)
    for n in row['ref']:refs[n['pitch']].append(n['start'])
    for ts in refs.values():ts.sort()
    # Strong agreement or nearby reference can indicate a missing or slightly
    # shifted annotation. Keep the candidate's label but reduce negative weight.
    x=row['X']
    # Two heads each have onset confidence from the narrow central window;
    # vector layout: five global fields, then 60 features per head.
    agree=np.minimum(x[:,7],x[:,67])
    for i,n in enumerate(row['pool']):
        if y[i]:continue
        ts=refs[n['pitch']];t=n['start']
        if bisect_right(ts,t+.085)>bisect_left(ts,t-.085):w[i]=.20
        elif agree[i]>=.60:w[i]=.35 if row['kind'][i] else .55
        elif agree[i]>=.35:w[i]=.65
    return w

def fit(real,controlled,partial,real_weight):
    rs=real+controlled
    xs=[];ys=[];ws=[]
    for r in rs:
        n=len(r['y'])
        if not n:continue
        weight=reliability(r,partial)
        if r['condition']=='real':
            a=r['artist'];cnt=sum(z['artist']==a for z in real)
            total=real_weight/(len(set(z['artist'] for z in real))*cnt)
        else:
            total=(1-real_weight)/len(controlled)
        xs.append(r['X']);ys.append(r['y']);ws.append(total*weight/max(1e-8,weight.sum()))
    x=np.concatenate(xs);y=np.concatenate(ys);w=np.concatenate(ws);w/=w.mean()
    m=make_pipeline(StandardScaler(),LogisticRegression(C=.025,max_iter=400,random_state=SEED))
    m.fit(x,y,logisticregression__sample_weight=w);return m

def main():
    OUT.mkdir(exist_ok=True)
    manifest=json.loads((E/'real-manifest-calibrated.json').read_text())
    dev=list(rows(manifest,('train','validation')));artists=sorted(set(r['artist'] for r in dev))
    controlled=[load_row(p) for p in sorted(CACHE.glob('train-*.json'))]
    opts=[]
    for partial in (False,True):
        for weight in (.55,.80):
            ps=[None]*len(dev)
            for a in artists:
                m=fit([r for r in dev if r['artist']!=a],controlled,partial,weight)
                for i,r in enumerate(dev):
                    if r['artist']==a:ps[i]=m.predict_proba(r['X'])[:,1]
                print('partial fold',partial,weight,a,flush=True)
            selected=select(dev,ps);print('PARTIAL OOF',partial,weight,selected,flush=True);opts.append((selected,partial,weight))
    s,partial,weight=max(opts,key=lambda x:x[0][0]);gain,prune,add,worst=s
    cfg=dict(partial=partial,real_weight=weight,prune=prune,add=add,validation_gain=gain,worst=worst)
    (OUT/'frozen.json').write_text(json.dumps(cfg,indent=2));print('FROZEN',cfg,flush=True)
    m=fit(dev,controlled,partial,weight);result=[]
    for r in rows(manifest,('test',)):
        out=modify(r,m.predict_proba(r['X'])[:,1],prune,add)
        result.append(dict(case=r['tag'],baseline=metric(r,r['base']),final=metric(r,out)))
        print('test',r['tag'],{k:round(result[-1][k]['f1']*100,3) for k in ('baseline','final')},flush=True)
    (OUT/'test.json').write_text(json.dumps(result,indent=2))
    print('PARTIAL MACRO',{k:round(float(np.mean([r[k]['f1'] for r in result]))*100,3) for k in ('baseline','final')},flush=True)
    sc=m.named_steps['standardscaler'];lr=m.named_steps['logisticregression']
    (OUT/'model.json').write_text(json.dumps({'mean':sc.mean_.tolist(),'scale':sc.scale_.tolist(),'coef':lr.coef_[0].tolist(),'bias':float(lr.intercept_[0])}))

if __name__=='__main__':main()
