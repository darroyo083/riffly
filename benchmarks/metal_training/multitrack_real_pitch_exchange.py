"""Conservative pitch-hypothesis exchange for local guitar recordings.

A proposed replacement must already exist as an acoustic candidate. Classifier
learns the specific event 'baseline false + alternate true', not a rule that
all octave-related notes are duplicates. Neither reference nor song ID is an
inference input. All model/threshold selection is grouped by development artist.
"""
import json
from bisect import bisect_left,bisect_right
from collections import defaultdict
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from multitrack_real_conservative import E,CACHE,rows,matrix,metric
OUT=CACHE.parent/'real-pitch-exchange'
SEED=4321
INTERVALS=(-24,-19,-12,-7,-2,-1,1,2,7,12,19,24)

def pairs(row,view):
    pool=row['pool'];kind=row['kind'];x=matrix(row,view)
    by=defaultdict(list)
    for i,n in enumerate(pool):
        if not kind[i]:by[n['pitch']].append((n['start'],i))
    for ts in by.values():ts.sort()
    # Candidate must be a different pitch at a nearby observed attack.
    existing=defaultdict(list)
    for n in row['base']:existing[n['pitch']].append(n['start'])
    for ts in existing.values():ts.sort()
    left=[];right=[];extra=[]
    for i,n in enumerate(pool):
        if not kind[i]:continue
        p,t=n['pitch'],n['start']
        for leap in INTERVALS:
            ts=by[p+leap]
            lo=bisect_left(ts,(t-.06,-1));hi=bisect_right(ts,(t+.06,len(pool)))
            for s,j in ts[lo:hi]:
                keep=existing[p+leap]
                if bisect_right(keep,s+.036)>bisect_left(keep,s-.036):continue
                left.append(i);right.append(j)
                extra.append([leap/24,(s-t)/.06,abs(s-t)/.06])
    l=np.array(left,int);r=np.array(right,int)
    if not len(l):return np.zeros((0,3*x.shape[1]+3),np.float32),l,r,np.empty(0,np.int8)
    z=np.concatenate((x[l],x[r],x[r]-x[l],np.array(extra,np.float32)),axis=1)
    y=((row['y'][l]==0)&(row['y'][r]>0)).astype(np.int8)
    return z,l,r,y

def fit(rows,view):
    xx=[];yy=[];ww=[]
    for r in rows:
        x,l,a,y=r[view]
        if not len(y):continue
        xx.append(x);yy.append(y)
        count=sum(z['artist']==r['artist'] for z in rows)
        ww.append(np.full(len(y),1/(count*len(y))))
    x=np.concatenate(xx);y=np.concatenate(yy);w=np.concatenate(ww);w/=w.mean()
    m=make_pipeline(StandardScaler(),LogisticRegression(C=.018,max_iter=400,random_state=SEED))
    m.fit(x,y,logisticregression__sample_weight=w);return m

def proba(m,row,view):
    x,*_=row[view]
    return m.predict_proba(x)[:,1] if len(x) else np.empty(0)

def exchange(row,prob,view,threshold):
    _,left,right,_=row[view];pool=row['pool'];used_left=set();used_right=set()
    out={ (n['pitch'],n['start'],n['end']):dict(n) for n in row['base'] }
    key=lambda n:(n['pitch'],n['start'],n['end'])
    added=defaultdict(list)
    count=0
    for i in np.argsort(-prob):
        if prob[i]<threshold:break
        a,b=int(left[i]),int(right[i])
        if a in used_left or b in used_right:continue
        old,new=pool[a],pool[b]
        if key(old) not in out or any(abs(new['start']-t)<=.036 for t in added[new['pitch']]):continue
        del out[key(old)];out[key(new)]=dict(new)
        used_left.add(a);used_right.add(b);added[new['pitch']].append(new['start']);count+=1
    return sorted(out.values(),key=lambda n:n['start']),count

def select(rs,ps,view):
    base=[metric(r,r['base']) for r in rs];rank=[]
    for th in (.50,.55,.60,.65,.70,.75,.80,.85,.90,.95,.98,1.1):
        outcomes=[exchange(r,p,view,th) for r,p in zip(rs,ps)]
        z=[metric(r,seq) for r,(seq,n) in zip(rs,outcomes)]
        diffs=[]
        for a in sorted(set(r['artist'] for r in rs)):
            ix=[i for i,r in enumerate(rs) if r['artist']==a]
            diffs.append(float(np.mean([z[i]['f1']-base[i]['f1'] for i in ix])))
        if min(diffs)<-.003:continue
        rank.append((float(np.mean(diffs)),th,sum(n for seq,n in outcomes),min(diffs)))
    return max(rank,default=(0.,1.1,0,0.),key=lambda x:x[0])

def main():
    OUT.mkdir(exist_ok=True)
    manifest=json.loads((E/'real-manifest-calibrated.json').read_text())
    dev=list(rows(manifest,('train','validation')));artists=sorted(set(r['artist'] for r in dev));opts=[]
    for view in ('stem','both'):
        for r in dev:r[view]=pairs(r,view)
        ps=[None]*len(dev)
        for a in artists:
            m=fit([r for r in dev if r['artist']!=a],view)
            for i,r in enumerate(dev):
                if r['artist']==a:ps[i]=proba(m,r,view)
            print('exchange fold',view,a,flush=True)
        s=select(dev,ps,view);print('exchange OOF',view,s,flush=True);opts.append((s,view))
    s,view=max(opts,key=lambda x:x[0][0]);gain,th,count,worst=s
    (OUT/'frozen.json').write_text(json.dumps(dict(view=view,threshold=th,validation_gain=gain,validation_swaps=count,worst=worst),indent=2))
    print('FROZEN',s,view,flush=True)
    m=fit(dev,view);result=[]
    for r in rows(manifest,('test',)):
        r[view]=pairs(r,view);out,n=exchange(r,proba(m,r,view),view,th)
        z=dict(case=r['tag'],baseline=metric(r,r['base']),exchange=metric(r,out),swaps=n)
        print('test',z,flush=True);result.append(z)
    (OUT/'test.json').write_text(json.dumps(result,indent=2))
    print('EXCHANGE MACRO',{k:round(float(np.mean([r[k]['f1'] for r in result]))*100,3) for k in ('baseline','exchange')},flush=True)
    sc=m.named_steps['standardscaler'];lr=m.named_steps['logisticregression']
    (OUT/'model.json').write_text(json.dumps({'mean':sc.mean_.tolist(),'scale':sc.scale_.tolist(),'coef':lr.coef_[0].tolist(),'bias':float(lr.intercept_[0])}))

if __name__=='__main__':main()
