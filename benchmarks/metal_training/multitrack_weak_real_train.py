"""Replay the expanded exact corpus with a weakly labelled real session.

The only newly introduced labels are acoustic agreement scores from the two
physically separate supplied guitar stems. Unknown candidates are excluded,
and weak examples receive a small capped share of the training objective.
No reference score is inferred for the real band session.
"""
import json,hashlib,collections
from pathlib import Path
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from multitrack_expanded_train import D,OUT as CACHE,OLD_CACHE,CONDITIONS,old_controlled,real_rows,comparator,select
from multitrack_event_verifier import E,load_row,metric,predict,portable
OUT=D/'weak-replay'

def fit(rows,weak,weight):
    new_w,old_w,real_w=(.6*(1-weight),.2*(1-weight),.2*(1-weight))
    new=[r for r in rows if r['domain']=='new' and len(r['y'])]
    old=[r for r in rows if r['domain']=='old' and len(r['y'])]
    real=[r for r in rows if r['domain']=='real' and len(r['y'])]
    counts=collections.Counter(g for r in new for g in r['groups'])
    groups=collections.Counter(r['condition'] for r in new)
    ww=[(sum(1/counts[g] for g in r['groups'])/2)**.5 for r in new]
    totals=collections.defaultdict(float)
    for r,w in zip(new,ww):totals[r['condition']]+=w
    rr=collections.Counter(r['artist'] for r in real)
    xs=[];ys=[];ws=[]
    for r,w in zip(new,ww):
        xs.append(r['X']);ys.append(r['y']);ws.append(np.full(len(r['y']),new_w/len(groups)*w/totals[r['condition']]/len(r['y'])))
    for r in old:
        xs.append(r['X']);ys.append(r['y']);ws.append(np.full(len(r['y']),old_w/len(old)/len(r['y'])))
    for r in real:
        xs.append(r['X']);ys.append(r['y']);ws.append(np.full(len(r['y']),real_w/len(rr)/rr[r['artist']]/len(r['y'])))
    for r in weak:
        if not len(r['y']):continue
        w=r['certainty'];xs.append(r['X']);ys.append(r['y']);ws.append(weight/len(weak)*w/max(1e-8,w.sum()))
    x=np.concatenate(xs);y=np.concatenate(ys);w=np.concatenate(ws);w/=w.mean()
    m=HistGradientBoostingClassifier(max_iter=115,learning_rate=.065,max_leaf_nodes=15,min_samples_leaf=65,l2_regularization=6,early_stopping=False,random_state=61219)
    m.fit(x,y,sample_weight=w);return m

def main():
    OUT.mkdir(exist_ok=True)
    metadata=json.loads((E/'real-manifest-calibrated.json').read_text())
    heldout=sorted({r['artist'] for r in metadata.values() if r['split']=='train'},key=lambda a:hashlib.sha256(('expanded-real-validation:'+a).encode()).hexdigest())[0]
    train=[load_row(p) for p in sorted(CACHE.glob('train-*.json'))]+list(old_controlled('train'))+list(real_rows('train',heldout))
    val=[load_row(p) for p in sorted(CACHE.glob('validation-*.json'))]+list(old_controlled('validation'))+list(real_rows('validation',heldout))
    weak=[]
    for p in sorted((D/'weak-real-stems/events').glob('*.json')):
        r=load_row(p);r['certainty']=np.load(p.with_suffix('.weights.npy'));weak.append(r)
    print('weak real retained',sum(len(r['y']) for r in weak),'positives',sum(int(r['y'].sum()) for r in weak),flush=True)
    if not weak or not sum(len(r['y']) for r in weak):raise RuntimeError('No reliable teacher examples')
    legacy=json.loads((OLD_CACHE/'model.json').read_text());legacy_th=json.loads((OLD_CACHE/'frozen.json').read_text())['thresholds']
    comp=[comparator(r,legacy,legacy_th) for r in val];options=[]
    for weight in (.08,.15):
        model=fit(train,weak,weight);ps=[model.predict_proba(r['X'])[:,1] if len(r['X']) else np.empty(0) for r in val]
        chosen=select(val,ps,comp);options.append((chosen,weight,model));print('WEAK VAL',weight,chosen[:3],flush=True)
    selected,weight,model=max(options,key=lambda o:o[0][0]);gain,th,diffs,refs=selected
    config=dict(gain=gain,thresholds=th,weak_weight=weight,validation=diffs,validation_existing=refs)
    (OUT/'frozen.json').write_text(json.dumps(config,indent=2));(OUT/'model.json').write_text(json.dumps(portable(model),separators=(',',':')))
    print('WEAK FROZEN',config,flush=True)
    tests=[load_row(p) for p in sorted(CACHE.glob('test-*.json'))]+list(old_controlled('test'))+list(real_rows('test',heldout))
    prospective=E/'prospective/event-candidates.json'
    if prospective.is_file():
        row=load_row(prospective);row.update(domain='real',condition='prospective');tests.append(row)
    result=[]
    for row in tests:
        z=dict(case=row['tag'],condition=row['condition'],kind_source=row.get('kind_source'),**comparator(row,legacy,legacy_th))
        pred=predict(row,model.predict_proba(row['X'])[:,1] if len(row['X']) else np.empty(0),th)
        z['weak']=metric(row,pred);result.append(z)
    (OUT/'test.json').write_text(json.dumps(result,indent=2))
    for cond in sorted(set(r['condition'] for r in result))+['real-commercial']:
        rs=[r for r in result if (r['condition'].startswith('real-') if cond=='real-commercial' else r['condition']==cond)]
        if rs:print('WEAK',cond,{k:round(float(np.mean([r[k]['f1'] for r in rs]))*100,3) for k in ('stable','standard','robust','verified','weak')},flush=True)
if __name__=='__main__':main()
