"""Artist-disjoint conservative event calibration on authorized local recordings.

The previous model used one real validation artist; this experiment performs
out-of-fold scoring across all five developmental artists. Candidates refer
only to detections from the local audio. Two reserved test artists are opened
only after model family, thresholds and confidence policy have been frozen.
"""
import json
from pathlib import Path
from bisect import bisect_left,bisect_right
from collections import defaultdict
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from multitrack_event_verifier import E, OUT as CACHE, load_row, metric, portable
from pitchnet import STEP, LOW, HIGH

OUT=CACHE.parent/'real-conservative'
SEED=7251


def mix_features(pool, stem, mix):
    # Independent probability view of the same original mix, rather than a
    # second adapter seeing the same separated audio.
    ts=np.array([n['start'] for n in pool]);js=np.array([n['pitch']-LOW for n in pool]);i=np.rint(ts/STEP).astype(int)
    fs=[]
    for p in (stem,mix):
        T,P=p.shape[1:]
        def get(c,delta,offsets):
            t=i[:,None]+np.array(offsets)[None,:];j=js+delta
            return p[c,np.clip(t,0,T-1),np.clip(j,0,P-1)[:,None]]*((t>=0)&(t<T)&(0<=j[:,None])&(j[:,None]<P))
        for c in (0,1):
            for a,b in [(-6,-1),(-2,3),(0,10),(10,22)]:
                q=get(c,0,range(a,b));fs.extend((q.max(1),q.mean(1)))
            for d in (-12,12,19,24):
                fs.append(get(c,d,range(-3,6)).max(1))
            q=get(c,0,range(-5,6));fs.append((q.argmax(1)-5)/5)
    return np.stack(fs,axis=1).astype(np.float32)


def rows(manifest, split):
    for i,(name,meta) in enumerate(manifest.items()):
        if meta['split'] not in split:continue
        row=load_row(CACHE/f"real-{meta['split']}-{i:02}.json")
        row['artist']=meta['artist']
        p=np.load(E/'mix-maps'/f'{name}-stem.npy').astype(np.float32)
        q=np.load(E/'mix-maps'/f'{name}-mix.npy').astype(np.float32)
        row['extra']=mix_features(row['pool'],p,q)
        yield row


def matrix(row,view):
    return row['X'] if view=='stem' else np.concatenate((row['X'],row['extra']),axis=1)


def fit(rs,view,family):
    x=np.concatenate([matrix(r,view) for r in rs]);y=np.concatenate([r['y'] for r in rs])
    counts={a:sum(r['artist']==a for r in rs) for a in {r['artist'] for r in rs}}
    w=np.concatenate([np.full(len(r['y']),1/(counts[r['artist']]*len(r['y']))) for r in rs]);w/=w.mean()
    if family=='tree':
        m=HistGradientBoostingClassifier(max_iter=90,learning_rate=.06,max_leaf_nodes=12,min_samples_leaf=65,l2_regularization=7,early_stopping=False,random_state=SEED)
        m.fit(x,y,sample_weight=w)
    else:
        m=make_pipeline(StandardScaler(),LogisticRegression(C=.03,max_iter=400,random_state=SEED))
        m.fit(x,y,logisticregression__sample_weight=w)
    return m


def scores(m,row,view):return m.predict_proba(matrix(row,view))[:,1]


def modify(row,p,prune,add):
    # Start with exactly the baseline; never re-rank/retime existing events.
    # This avoids accidental removal of real rapid repeats due to NMS.
    out=[];by=defaultdict(list)
    for n in row['base']:
        by[n['pitch']].append(n['start'])
    for times in by.values():times.sort()
    candidates=row['pool'];lookup={(n['pitch'],n['start'],n['end']):float(v) for n,v,k in zip(candidates,p,row['kind']) if k}
    for n in row['base']:
        v=lookup.get((n['pitch'],n['start'],n['end']),1.)
        if v>=prune:out.append(n)
    # Compare against all original baseline attacks to avoid replacing a
    # pruned existing note with a nearly identical extra candidate.
    for i in np.argsort(-p):
        if row['kind'][i] or p[i]<add:continue
        n=candidates[i];t=n['start'];ts=by[n['pitch']]
        if bisect_right(ts,t+.036)>bisect_left(ts,t-.036):continue
        out.append(n);ts.append(t);ts.sort()
    return sorted(out,key=lambda n:n['start'])


def select(rs,ps):
    base=[metric(r,r['base']) for r in rs]
    opts=[]
    for prune in (0.,.015,.03,.05,.075,.10,.15,.20,.25):
        for add in (.35,.45,.55,.65,.75,.85,.95,1.1):
            z=[metric(r,modify(r,p,prune,add)) for r,p in zip(rs,ps)]
            # Require no meaningful recall or score regression for ANY dev artist.
            # Average by artist, not track length or number of songs.
            diffs=[]
            valid=True
            for artist in sorted(set(r['artist'] for r in rs)):
                ix=[i for i,r in enumerate(rs) if r['artist']==artist]
                if sum(z[i]['hits'] for i in ix)<.985*sum(base[i]['hits'] for i in ix):valid=False;break
                d=float(np.mean([z[i]['f1']-base[i]['f1'] for i in ix]))
                if d<-.005:valid=False;break
                diffs.append(d)
            if valid:opts.append((float(np.mean(diffs)),prune,add,min(diffs)))
    return max(opts,default=(0.,0.,1.1,0.),key=lambda x:x[0])


def main():
    OUT.mkdir(exist_ok=True)
    manifest=json.loads((E/'real-manifest-calibrated.json').read_text())
    dev=list(rows(manifest,('train','validation')))
    artists=sorted(set(r['artist'] for r in dev));options=[]
    for view in ('stem','both'):
        for family in ('linear','tree'):
            ps=[None]*len(dev)
            for a in artists:
                model=fit([r for r in dev if r['artist']!=a],view,family)
                for i,r in enumerate(dev):
                    if r['artist']==a:ps[i]=scores(model,r,view)
                print('fold complete',view,family,a,flush=True)
            selected=select(dev,ps)
            print('OOF',view,family,selected,flush=True)
            options.append((selected,view,family))
    selected,view,family=max(options,key=lambda o:o[0][0])
    gain,prune,add,worst=selected
    config=dict(view=view,family=family,prune=prune,add=add,validation_gain=gain,worst_artist=worst)
    (OUT/'frozen.json').write_text(json.dumps(config,indent=2))
    print('FROZEN',config,flush=True)
    m=fit(dev,view,family)
    if family=='tree':
        (OUT/'model.json').write_text(json.dumps(portable(m),separators=(',',':')))
    else:
        scale=m.named_steps['standardscaler'];lr=m.named_steps['logisticregression']
        (OUT/'model.json').write_text(json.dumps({'mean':scale.mean_.tolist(),'scale':scale.scale_.tolist(),'coef':lr.coef_[0].tolist(),'bias':float(lr.intercept_[0])}))
    result=[]
    for r in rows(manifest,('test',)):
        final=modify(r,scores(m,r,view),prune,add)
        result.append(dict(case=r['tag'],**{k:metric(r,n) for k,n in [('stable',r['raw']),('baseline',r['base']),('final',final)]}))
        print('test',r['tag'],{k:round(result[-1][k]['f1']*100,3) for k in ('stable','baseline','final')},flush=True)
    (OUT/'test.json').write_text(json.dumps(result,indent=2))
    print('TEST REAL MACRO',{k:round(float(np.mean([r[k]['f1'] for r in result]))*100,3) for k in ('stable','baseline','final')},flush=True)

if __name__=='__main__':main()
