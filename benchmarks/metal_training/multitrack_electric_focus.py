"""Electric-domain weighting on the already frozen expanded corpus.

Because processed acoustic recordings are not substitutes for recorded
electric guitars, assign the electric/electric, mixed and acoustic/acoustic
groups fixed relative weights of 3:1:0.35. The split and thresholds are selected
only from development validation; all earlier held-out results are diagnostic.
"""
import json,hashlib,collections
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from multitrack_expanded_train import D,OUT as CACHE,OLD_CACHE,old_controlled,real_rows,comparator,select
from multitrack_event_verifier import E,load_row,metric,predict,portable
OUT=D/'electric-focus'
KIND={'ee':3.,'ea':1.,'aa':.35}

def fit(rows):
    new=[r for r in rows if r['domain']=='new' and len(r['y'])]
    old=[r for r in rows if r['domain']=='old' and len(r['y'])]
    real=[r for r in rows if r['domain']=='real' and len(r['y'])]
    # Favor true electric source pairs, separate from the acoustic augmentation,
    # and keep isolation examples represented independently from simulation.
    weights=[KIND[r['kind_source']] for r in new];by=collections.defaultdict(float)
    for r,w in zip(new,weights):by[r['condition']]+=w
    rr=collections.Counter(r['artist'] for r in real)
    xs=[];ys=[];ws=[]
    for r,w in zip(new,weights):
        xs.append(r['X']);ys.append(r['y']);ws.append(np.full(len(r['y']),.55/len(by)*w/by[r['condition']]/len(r['y'])))
    for r in old:
        xs.append(r['X']);ys.append(r['y']);ws.append(np.full(len(r['y']),.20/len(old)/len(r['y'])))
    for r in real:
        xs.append(r['X']);ys.append(r['y']);ws.append(np.full(len(r['y']),.25/len(rr)/rr[r['artist']]/len(r['y'])))
    x=np.concatenate(xs);y=np.concatenate(ys);w=np.concatenate(ws);w/=w.mean()
    m=HistGradientBoostingClassifier(max_iter=115,learning_rate=.065,max_leaf_nodes=15,min_samples_leaf=65,l2_regularization=6,early_stopping=False,random_state=61219)
    m.fit(x,y,sample_weight=w);return m

def main():
    OUT.mkdir(exist_ok=True)
    metadata=json.loads((E/'real-manifest-calibrated.json').read_text())
    heldout=sorted({r['artist'] for r in metadata.values() if r['split']=='train'},key=lambda a:hashlib.sha256(('expanded-real-validation:'+a).encode()).hexdigest())[0]
    train=[load_row(p) for p in sorted(CACHE.glob('train-*.json'))]+list(old_controlled('train'))+list(real_rows('train',heldout))
    val=[load_row(p) for p in sorted(CACHE.glob('validation-*.json'))]+list(old_controlled('validation'))+list(real_rows('validation',heldout))
    legacy=json.loads((OLD_CACHE/'model.json').read_text());legacy_th=json.loads((OLD_CACHE/'frozen.json').read_text())['thresholds']
    m=fit(train);pr=[m.predict_proba(r['X'])[:,1] if len(r['X']) else np.empty(0) for r in val]
    selected=select(val,pr,[comparator(r,legacy,legacy_th) for r in val]);gain,th,diffs,refs=selected
    config=dict(gain=gain,thresholds=th,kind_weights=KIND,validation=diffs,validation_existing=refs)
    (OUT/'frozen.json').write_text(json.dumps(config,indent=2));(OUT/'model.json').write_text(json.dumps(portable(m),separators=(',',':')))
    print('ELECTRIC FROZEN',config,flush=True)
    tests=[load_row(p) for p in sorted(CACHE.glob('test-*.json'))]+list(old_controlled('test'))+list(real_rows('test',heldout))
    prospective=E/'prospective/event-candidates.json'
    if prospective.is_file():
        row=load_row(prospective);row.update(domain='real',condition='prospective');tests.append(row)
    result=[]
    for row in tests:
        data=dict(case=row['tag'],condition=row['condition'],kind_source=row.get('kind_source'),**comparator(row,legacy,legacy_th))
        p=m.predict_proba(row['X'])[:,1] if len(row['X']) else np.empty(0)
        data['electric']=metric(row,predict(row,p,th));result.append(data)
    (OUT/'test.json').write_text(json.dumps(result,indent=2))
    for cond in sorted(set(r['condition'] for r in result))+['real-commercial','actual-electric']:
        rs=[r for r in result if ((r['condition'].startswith('real-') if cond=='real-commercial' else (r['condition']=='isolated' and r['kind_source']=='ee') if cond=='actual-electric' else r['condition']==cond))]
        if rs:print('ELECTRIC',cond,{k:round(float(np.mean([r[k]['f1'] for r in rs]))*100,3) for k in ('stable','standard','robust','verified','electric')},flush=True)
if __name__=='__main__':main()
