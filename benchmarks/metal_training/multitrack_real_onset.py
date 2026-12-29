"""Learn a bounded onset correction rather than moving notes to a beat grid.

Labels use only the authorized developmental references and frozen alignment.
Evaluate calibration by holding out entire artists before opening final test.
No score or known song identifier enters the feature vector at inference.
"""
import json
from bisect import bisect_left,bisect_right
from collections import defaultdict
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from multitrack_real_conservative import E,CACHE,rows,matrix
from expanded_capture import pair

OUT=CACHE.parent/'real-onset-regression'
SEED=9271


def matched(row):
    inds=np.flatnonzero(row['kind']==1)
    ns=[row['pool'][i] for i in inds]
    pairs=pair(row['ref'],ns,.10)
    take=np.array([inds[j] for i,j in pairs],int)
    target=np.array([row['ref'][i]['start']-ns[j]['start'] for i,j in pairs],np.float32)
    return take,target


def fit(rows,view,family):
    xx=[];yy=[];ww=[]
    artists={r['artist'] for r in rows}
    for r in rows:
        take,y=matched(r)
        if not len(take):continue
        xx.append(matrix(r,view)[take]);yy.append(y)
        count=sum(z['artist']==r['artist'] for z in rows)
        ww.append(np.full(len(y),1/(count*len(y))))
    x=np.concatenate(xx);y=np.concatenate(yy);w=np.concatenate(ww);w/=w.mean()
    if family=='ridge':
        m=make_pipeline(StandardScaler(),Ridge(alpha=35))
        m.fit(x,y,ridge__sample_weight=w)
    else:
        m=HistGradientBoostingRegressor(loss='absolute_error',learning_rate=.07,max_iter=70,max_leaf_nodes=12,min_samples_leaf=65,l2_regularization=7,early_stopping=False,random_state=SEED)
        m.fit(x,y,sample_weight=w)
    return m


def adjust(row,deltas,strength,limit,gate):
    by=defaultdict(list)
    for n in row['base']:by[n['pitch']].append(n['start'])
    for times in by.values():times.sort()
    candidates=row['pool']
    offsets={(n['pitch'],n['start'],n['end']):float(v) for n,v,k in zip(candidates,deltas,row['kind']) if k}
    out=[]
    for n in row['base']:
        t=n['start'];value=np.clip(offsets.get((n['pitch'],t,n['end']),0.)*strength,-limit,limit)
        if abs(value)<gate:out.append(n);continue
        ts=by[n['pitch']]
        i=bisect_left(ts,t-.000001);j=bisect_right(ts,t+.000001)
        lo=(t+ts[i-1])/2+.002 if i else 0
        hi=(t+ts[j])/2-.002 if j<len(ts) else t+limit
        v=max(lo,min(hi,t+value, n['end']-.005))
        out.append(dict(n,start=v,end=max(v+.005,n['end']+v-t)))
    return sorted(out,key=lambda a:a['start'])


def metric(row,notes,tol=.05):
    n=len(pair(row['ref'],notes,tol))
    return 2*n/max(1,len(row['ref'])+len(notes))


def select(rs,ds):
    base=[(metric(r,r['base']),metric(r,r['base'],.025)) for r in rs]
    opts=[]
    for strength in (.25,.5,.75,1.):
        for limit in (.02,.04,.06):
            for gate in (.005,.01,.02):
                pred=[adjust(r,d,strength,limit,gate) for r,d in zip(rs,ds)]
                z=[(metric(r,n),metric(r,n,.025)) for r,n in zip(rs,pred)]
                diff=[];d25=[]
                for a in set(r['artist'] for r in rs):
                    ids=[i for i,r in enumerate(rs) if r['artist']==a]
                    diff.append(float(np.mean([z[i][0]-base[i][0] for i in ids])))
                    d25.append(float(np.mean([z[i][1]-base[i][1] for i in ids])))
                if min(diff)<-.005 or min(d25)<-.01:continue
                opts.append((float(np.mean(diff)+.15*np.mean(d25)),strength,limit,gate,float(np.mean(diff)),float(np.mean(d25))))
    return max(opts,default=(0.,0.,.04,.01,0.,0.),key=lambda x:x[0])


def main():
    OUT.mkdir(exist_ok=True)
    manifest=json.loads((E/'real-manifest-calibrated.json').read_text())
    dev=list(rows(manifest,('train','validation')));artists=sorted(set(r['artist'] for r in dev));opts=[]
    for view in ('stem','both'):
        for family in ('ridge','tree'):
            ds=[None]*len(dev)
            for a in artists:
                model=fit([r for r in dev if r['artist']!=a],view,family)
                for i,r in enumerate(dev):
                    if r['artist']==a:ds[i]=model.predict(matrix(r,view))
                print('onset fold',view,family,a,flush=True)
            selected=select(dev,ds);opts.append((selected,view,family));print('ONSET OOF',view,family,selected,flush=True)
    best,view,family=max(opts,key=lambda x:x[0][0])
    _,strength,limit,gate,_,_=best
    config=dict(view=view,family=family,policy=(strength,limit,gate),validation=best)
    (OUT/'frozen.json').write_text(json.dumps(config,indent=2));print('FROZEN',config,flush=True)
    model=fit(dev,view,family);result=[]
    for r in rows(manifest,('test',)):
        out=adjust(r,model.predict(matrix(r,view)),strength,limit,gate)
        z=dict(case=r['tag'],baseline=metric(r,r['base']),corrected=metric(r,out),baseline25=metric(r,r['base'],.025),corrected25=metric(r,out,.025))
        result.append(z);print('test',z,flush=True)
    (OUT/'test.json').write_text(json.dumps(result,indent=2))
    print('ONSET MACRO',{k:round(float(np.mean([z[k] for z in result]))*100,3) for k in ('baseline','corrected','baseline25','corrected25')},flush=True)
    if family=='ridge':
        sc=model.named_steps['standardscaler'];rg=model.named_steps['ridge']
        (OUT/'model.json').write_text(json.dumps({'mean':sc.mean_.tolist(),'scale':sc.scale_.tolist(),'coef':rg.coef_.tolist(),'bias':float(rg.intercept_)}))
    else:
        (OUT/'model.json').write_text(json.dumps({'bias':float(model._baseline_prediction[0,0]),'trees':[[[float(n['value']),int(n['feature_idx']),float(n['num_threshold']),int(n['left']),int(n['right']),int(n['is_leaf']),int(n['missing_go_to_left'])] for n in iteration[0].nodes] for iteration in model._predictors]}))

if __name__=='__main__':main()
