"""Contextual ranking experiment using local, already captured audio candidates.

No network, no audio downloads, no inferred score filling. Validation selection
is fixed before opening the previously used diagnostic test partition. New
features contain no reference, artist, absolute time, or corruption label.
"""
from bisect import bisect_left, bisect_right, insort
from collections import Counter, defaultdict
import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from benchmarks.compare_gp import optimal_pair

SEED = 16293
TOL = .05


def load_row(path):
    row = json.loads(path.read_text(encoding='utf-8'))
    with np.load(path.with_suffix('.npz'), allow_pickle=False) as cache:
        row.update(X=cache['X'].astype(np.float32), kind=cache['kind'])
    return row


def labels(row):
    y = np.zeros(len(row['pool']), dtype=np.int8)
    for _, j in optimal_pair(row['ref'], row['pool'], TOL):
        y[j] = 1
    return y


def context_features(row):
    """Neighbor and clip-level evidence shared across pitch and time."""
    x = row['X']
    n = len(x)
    if n==0:
        return np.empty((0,319),np.float32)
    if x.shape!=(len(row['pool']),187):
        raise ValueError('Unexpected frozen event feature schema')
    cols = np.array([3,5,7,9,11,13,17,21,29,39,45,51,55,59,61,65,75,83,91,99,111,123,147,159,171,184,185,186])
    compact = x[:, cols]
    # Absolute clip position is deliberately excluded. Relative feature
    # strength helps distinguish strong guitar attacks in a noisy recording.
    med = np.median(compact, axis=0)
    q25, q75 = np.quantile(compact, [.25,.75], axis=0)
    relative = np.clip((compact-med)/np.maximum(q75-q25,.1), -8,8)
    t = np.array([a['start'] for a in row['pool']])
    p = np.array([a['pitch'] for a in row['pool']])
    k = row['kind'].astype(bool)
    ordered_p=np.sort(p);less=np.searchsorted(ordered_p,p,side='left')/n;greater=(n-np.searchsorted(ordered_p,p,side='right'))/n
    base_ratio=float(np.mean(k))
    order = np.argsort(t, kind='stable')
    ts = t[order]
    by_pitch = defaultdict(list)
    for j in order:
        by_pitch[int(p[j])].append((t[j],int(j)))
    output = np.zeros((n,len(cols)*3+20),np.float32)
    for j in range(n):
        near = order[np.searchsorted(ts,t[j]-.065):np.searchsorted(ts,t[j]+.065,side='right')]
        near = near[near!=j]
        same = near[p[near]==p[j]]
        harmonic = near[np.isin(p[near]-p[j],[-24,-19,-12,-7,7,12,19,24])]
        other = near[p[near]!=p[j]]
        idx = 0
        for g in (same,harmonic,other):
            v = np.max(compact[g],axis=0) if len(g) else np.zeros(len(cols))
            output[j,idx:idx+len(cols)] = compact[j]-v if len(g) else 0.
            idx += len(cols)
            output[j,idx:idx+3] = [min(len(g),12)/12, np.mean(k[g]) if len(g) else 0., min(abs(t[g]-t[j]))/.065 if len(g) else 1.]
            idx+=3
        pitch_events = by_pitch[int(p[j])]
        pos=bisect_left(pitch_events,(t[j],j))
        previous=t[j]-pitch_events[pos-1][0] if pos>0 else 1.
        following=pitch_events[pos+1][0]-t[j] if pos+1<len(pitch_events) else 1.
        # Distances and event counts only, never track metadata.
        count250=np.searchsorted(ts,t[j]+.25,side='right')-np.searchsorted(ts,t[j]-.25)
        output[j,idx:idx+11]=[min(previous,1.),min(following,1.),min(count250,40)/40.,min(len(near),20)/20.,base_ratio,min(len(other),20)/20.,len(same)>0,len(harmonic)>0, len(other)>0, less[j],greater[j]]
    return np.concatenate([x,relative.astype(np.float32),output],axis=1)


def count_matches(ref, actual, tol=TOL):
    """Linear sorted same-pitch cardinality (no timing-cost assignment)."""
    a,b=defaultdict(list),defaultdict(list)
    for n in ref:a[n['pitch']].append(n['start'])
    for n in actual:b[n['pitch']].append(n['start'])
    hits=0
    for pitch, left in a.items():
        left=sorted(left);right=sorted(b[pitch]);i=j=0
        while i<len(left) and j<len(right):
            if right[j]<left[i]-tol:j+=1
            elif right[j]>left[i]+tol:i+=1
            else:hits+=1;i+=1;j+=1
    return hits


def metric(row, actual):
    h=count_matches(row['ref'],actual)
    n,p=len(row['ref']),len(actual)
    return dict(hits=h, reference=n, predicted=p, f1=2*h/max(1,n+p))


def decode(row, probability, prune, add, gap=.032, mode='preserve'):
    """Only select observed hypotheses. Base notes are protected in preserve mode.

    Weighted scheduling is a separate alternative to greedy NMS. The same
    pitch exclusion is local only; different pitches can form chords.
    """
    pool=row['pool'];kind=row['kind'];out=[]
    probability=np.asarray(probability,dtype=float)
    if probability.shape!=(len(pool),) or not np.isfinite(probability).all():
        raise ValueError('One finite probability per candidate is required')
    if mode not in ('preserve','schedule','robust-preserve') or gap<0:
        raise ValueError('Invalid decoder policy')
    by_pitch=defaultdict(list)
    if mode=='preserve':
        key=lambda n:(n['pitch'],n['start'],n['end'])
        scores={key(n):float(v) for n,v,k in zip(pool,probability,kind) if k}
        for n in row['v1']:
            if scores.get(key(n),1.)>=prune:out.append(n)
            by_pitch[n['pitch']].append(n['start'])
        for ts in by_pitch.values():ts.sort()
        for i in np.argsort(-probability,kind='stable'):
            if kind[i] or probability[i]<add:continue
            n=pool[i];t=n['start'];ts=by_pitch[n['pitch']]
            if bisect_right(ts,t+gap)>bisect_left(ts,t-gap):continue
            insort(ts,t);out.append(n)
        return sorted(out,key=lambda a:a['start'])
    if mode=='robust-preserve':
        anchor=row['robust']
        # Associate robust acoustic detections with their closest candidate
        # features, using no reference. Keep unmatched anchor notes unchanged.
        association=row.get('robust_association')
        if association is None:
            association=dict(optimal_pair(anchor,pool,.036))
        for i,n in enumerate(anchor):
            j=association.get(i)
            if j is None or probability[j]>=prune:out.append(n)
            by_pitch[n['pitch']].append(n['start'])
        for ts in by_pitch.values():ts.sort()
        for j in np.argsort(-probability,kind='stable'):
            if probability[j]<add:break
            n=pool[j];t=n['start'];ts=by_pitch[n['pitch']]
            if bisect_right(ts,t+gap)>bisect_left(ts,t-gap):continue
            insort(ts,t);out.append(n)
        return sorted(out,key=lambda a:a['start'])
    # Solve maximum total excess posterior over the operating threshold,
    # subject to minimum separation. Do not select negative weights.
    for i,(n,score,base) in enumerate(zip(pool,probability,kind)):
        threshold=prune if base else add
        if score>threshold:by_pitch[n['pitch']].append((n['start'],i,float(score-threshold)))
    for values in by_pitch.values():
        values.sort();times=[v[0] for v in values];dp=[0.];parent=[]
        for i,(t,j,w) in enumerate(values):
            previous=bisect_left(times,t-gap,0,i)
            take=w+dp[previous]>dp[-1]
            dp.append(w+dp[previous] if take else dp[-1]);parent.append((take,previous))
        i=len(values)
        while i:
            take,previous=parent[i-1]
            if take:out.append(pool[values[i-1][1]]);i=previous
            else:i-=1
    return sorted(out,key=lambda a:a['start'])


def legacy_probability(model,x):
    scores=np.full(len(x),float(model['bias']),np.float64)
    for tree in model['trees']:
        nodes=np.asarray(tree);at=np.zeros(len(x),np.int32)
        while True:
            active=nodes[at,5]==0
            if not active.any():break
            i=np.flatnonzero(active);n=nodes[at[i]];v=x[i,n[:,1].astype(int)]
            left=np.where(np.isnan(v),n[:,6].astype(bool),v<=n[:,2])
            at[i]=np.where(left,n[:,3],n[:,4]).astype(int)
        scores+=nodes[at,0]
    return 1/(1+np.exp(-np.clip(scores,-35,35)))


def legacy_decode(row,probs,th):
    by=defaultdict(list);out=[]
    for i in np.argsort(-probs):
        n=row['pool'][i];t=n['start']
        if probs[i]<th[0 if row['kind'][i] else 1]:continue
        ts=by[n['pitch']]
        if bisect_right(ts,t+.032)>bisect_left(ts,t-.032):continue
        insort(ts,t);out.append(n)
    out.extend(n for n in row['base'] if not 28<=n['pitch']<=91)
    return out


def p1_group(group):
    normalized=str(group).lower().replace('_','-')
    return normalized=='p1' or normalized.startswith(('p1-','guitar-techs-p1'))


def read_split(root,split,exclude_p1=False):
    old=root/'real-two-guitars/event-verifier';new=root/'expanded-pairs-v2/event-verifier'
    manifest=json.loads((root/'expanded/real-manifest-calibrated.json').read_text())
    heldout=sorted({r['artist'] for r in manifest.values() if r['split']=='train'},key=lambda a:hashlib.sha256(('expanded-real-validation:'+a).encode()).hexdigest())[0]
    expanded=json.loads((new.parent/'manifest.json').read_text())
    for f in sorted(new.glob(f'{split}-*.json')):
        idx=int(f.stem.split('-')[1])
        if exclude_p1 and any(p1_group(g) for g in expanded['splits'][split][idx]['groups']):
            continue
        r=load_row(f);r['domain']='new';yield r
    # The old clean rows share the standard baseline seed; other historical
    # controlled rows used a different seed and cannot be replayed as-is.
    if split=='train':
        for f in sorted(old.glob('train-*-clean.json')):
            r=load_row(f);r.update(domain='old',condition='old-clean');yield r
    for i,m in enumerate(manifest.values()):
        actual='test' if m['split']=='test' else 'validation' if m['split']=='validation' or m['artist']==heldout else 'train'
        if actual!=split:continue
        r=load_row(old/f"real-{m['split']}-{i:02}.json")
        r.update(domain='real',condition='real-'+m['artist'],artist=m['artist']);yield r


def fit(rows,weights,family='tree'):
    from sklearn.ensemble import HistGradientBoostingClassifier
    if len(weights)==3:weights=(*weights,0.)
    group_counts=Counter(g for r in rows if r['domain']=='new' for g in r['groups'])
    conditions=Counter(r['condition'] for r in rows)
    new_weight={id(r):sum(1/group_counts[g] for g in r['groups'])/2 for r in rows if r['domain']=='new'}
    group_totals=defaultdict(float)
    for r in rows:
        if r['domain']=='new':group_totals[r['condition']]+=new_weight[id(r)]
    new_count=len(group_totals);real_count=len({r['artist'] for r in rows if r['domain']=='real'})
    technique_counts=Counter()
    for r in rows:
        if r['domain']=='technique':technique_counts[r['condition']]+=len(r['labels'])
    technique_total=sum(np.sqrt(v) for v in technique_counts.values())
    xs=[];ys=[];ws=[]
    for r in rows:
        y=r['labels'];domain=r['domain']
        if not len(y):continue
        if domain=='new':w=weights[0]/new_count*new_weight[id(r)]/group_totals[r['condition']]
        elif domain=='old':w=weights[1]/conditions[r['condition']]
        elif domain=='technique':
            if not weights[3]:continue
            w=weights[3]*np.sqrt(technique_counts[r['condition']])/technique_total/conditions[r['condition']]
        else:w=weights[2]/real_count/conditions[r['condition']]
        xs.append(r['context']);ys.append(y);ws.append(np.full(len(y),w/len(y)))
    x=np.concatenate(xs);y=np.concatenate(ys);w=np.concatenate(ws);w/=w.mean()
    if family=='linear':
        from sklearn.linear_model import LogisticRegression
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler
        model=make_pipeline(StandardScaler(),LogisticRegression(max_iter=160,C=.025,random_state=SEED))
        return model.fit(x,y,logisticregression__sample_weight=w)
    model=HistGradientBoostingClassifier(max_iter=130,learning_rate=.055,max_leaf_nodes=19,min_samples_leaf=65,l2_regularization=7,early_stopping=False,random_state=SEED)
    return model.fit(x,y,sample_weight=w)


def prepare(rows):
    for r in rows:
        r['labels']=labels(r);r['context']=context_features(r)
        r['robust_association']=dict(optimal_pair(r['robust'],r['pool'],.036))
    return rows


def baseline(row,legacy,thresholds):
    row['verified_candidates']=legacy_decode(row,legacy_probability(legacy,row['X']),thresholds)
    return {'stable':metric(row,row['raw']),'standard':metric(row,row['v1']),'robust':metric(row,row['robust']),'verified':metric(row,row['verified_candidates'])}


def adaptive_profile(row,prob,chunk_seconds,margin):
    """Choose acoustic profiles by estimated F1, not known corruption or score."""
    options=[row['robust'],row['v1'],row['verified_candidates'],decode(row,prob,.10,.65,mode='robust-preserve')]
    window=lambda t:int(t//chunk_seconds) if chunk_seconds else 0
    expected=defaultdict(float)
    for n,p in zip(row['pool'],prob):expected[window(n['start'])]+=float(p)
    counts=[];note_chunks=[]
    for seq in options:
        hit=dict(optimal_pair(seq,row['pool'],.036));chunks=defaultdict(list);positive=defaultdict(float)
        for i,n in enumerate(seq):
            c=window(n['start']);chunks[c].append(n);positive[c]+=float(prob[hit[i]]) if i in hit else .5
        counts.append(positive);note_chunks.append(chunks)
    result=[]
    for c in sorted({k for w in note_chunks for k in w}):
        scores=[2*v[c]/max(1.,len(w[c])+max(expected[c],v[c])) for v,w in zip(counts,note_chunks)]
        best=int(np.argmax(scores))
        if scores[best]-scores[0]<margin:best=0
        result+=note_chunks[best][c]
    return sorted(result,key=lambda n:n['start'])


def apply_policy(row,p,cfg):
    if cfg['mode']=='adaptive':return adaptive_profile(row,p,cfg['chunk_seconds'],cfg['margin'])
    return decode(row,p,cfg['prune'],cfg['add'],mode=cfg['mode'])


def search(rows,probs,base):
    cats=sorted({r['condition'] for r in rows});ix={c:[i for i,r in enumerate(rows) if r['condition']==c] for c in cats}
    best={c:max(('standard','robust','verified'),key=lambda k:float(np.mean([base[i][k]['f1'] for i in ix[c]]))) for c in cats}
    ref={c:[base[i][best[c]] for i in ix[c]] for c in cats}
    configs=[]
    def evaluate(cfg):
        results=[metric(r,apply_policy(r,p,cfg)) for r,p in zip(rows,probs)]
        diffs={c:float(np.mean([results[i]['f1']-z['f1'] for i,z in zip(ix[c],ref[c])])) for c in cats}
        real=[v for c,v in diffs.items() if c.startswith('real-')]
        controlled=[v for c,v in diffs.items() if c in ('clean','mild','strong')]
        gain=.45*float(np.mean(real))+.30*diffs['isolated']+.25*float(np.mean(controlled))
        valid=min(diffs.values())>=-.015 and all(sum(results[i]['hits'] for i in ix[c])>=.97*sum(z['hits'] for z in ref[c]) for c in cats)
        eligible=bool(valid and gain>=.01 and min(real)>=0.)
        configs.append(dict(cfg,gain=gain,valid=valid,eligible=eligible,category_deltas=diffs,baseline=best))
    for mode in ('preserve','schedule','robust-preserve'):
        for prune in (0.,.05,.10,.20,.30,.40):
            for add in (.35,.45,.55,.65,.75,.85,1.1):
                evaluate(dict(mode=mode,prune=prune,add=add))
    for chunk in (0.,8.):
        for margin in (.0,.015,.035):
            evaluate(dict(mode='adaptive',chunk_seconds=chunk,margin=margin))
    return max(configs,key=lambda z:(z['eligible'],z['valid'],z['gain']))


def summarize(rows,base):
    report={}
    for c in sorted({r['condition'] for r in rows}):
        ix=[i for i,r in enumerate(rows) if r['condition']==c]
        columns={k:round(100*float(np.mean([base[i][k]['f1'] for i in ix])),3) for k in base[0]}
        # Oracle upper bound only; this deliberately uses labels and is NOT deployable.
        upper=[]
        for i in ix:
            r=rows[i];h=int(r['labels'].sum());n=len(r['ref']);upper.append(2*h/max(1,n+h))
        report[c]={'clips':len(ix),**columns,'candidate_ceiling':round(100*float(np.mean(upper)),3)}
    return report


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--root',type=Path,required=True);ap.add_argument('--out',type=Path,required=True);ap.add_argument('--technique-root',type=Path,action='append');ap.add_argument('--family',choices=('tree','linear'),default='tree');args=ap.parse_args()
    root=args.root;args.out.mkdir(parents=True,exist_ok=True)
    old=root/'real-two-guitars/event-verifier';legacy=json.loads((old/'model.json').read_text());thresholds=json.loads((old/'frozen.json').read_text())['thresholds']
    train=prepare(list(read_split(root,'train',exclude_p1=bool(args.technique_root))));val=prepare(list(read_split(root,'validation',exclude_p1=bool(args.technique_root))))
    # The previously held-out P1 chord performances are excluded from ALL
    # evaluation of a model using P1 isolated-technique material.
    if args.technique_root:
        new=[load_row(p) for folder in args.technique_root for p in sorted((folder/'events').glob('train-*.json'))]
        if not new or any(r['domain']!='technique' or r['groups']!=['guitar-techs-p1'] for r in new):
            raise ValueError('Expected training-only P1 cache')
        train+=prepare(new)
    if args.technique_root and any(p1_group(g) for r in val for g in r.get('groups',[])):
        raise ValueError('P1 evaluation leakage')
    print('Train/validation candidate counts:',sum(len(r['pool']) for r in train),sum(len(r['pool']) for r in val),flush=True)
    base=[baseline(r,legacy,thresholds) for r in val];report=summarize(val,base)
    print('Validation baseline and oracle:',json.dumps(report),flush=True)
    options=[]
    for weights in (((.65,.10,.25),(.58,.08,.22,.12)) if args.technique_root else ((.65,.10,.25),(.40,.10,.50))):
        model=fit(train,weights,args.family);probs=[model.predict_proba(r['context'])[:,1] if len(r['pool']) else np.empty(0) for r in val]
        cfg=search(val,probs,base);cfg['weights']=weights;options.append((cfg,model,probs));print('Validation:',cfg,flush=True)
    cfg,model,probs=max(options,key=lambda o:(o[0]['eligible'],o[0]['valid'],o[0]['gain']))
    for r,z,p in zip(val,base,probs):z['contextual']=metric(r,apply_policy(r,p,cfg))
    cfg['family']=args.family;cfg['validation']=summarize(val,base);cfg['test_opened']=False;cfg['p1_excluded_from_evaluation']=bool(args.technique_root)
    # Small apparent wins after extensive development are not a promotion.
    cfg['gate_passed']=bool(cfg['valid'] and cfg['gain']>=.01 and min(v for c,v in cfg['category_deltas'].items() if c.startswith('real-'))>=0)
    (args.out/'report.json').write_text(json.dumps(cfg,indent=2),encoding='utf-8')
    print('FROZEN:',json.dumps(cfg),flush=True)
    if not cfg['gate_passed']:return
    test=prepare(list(read_split(root,'test',exclude_p1=bool(args.technique_root))));results=[]
    for r in test:
        z=baseline(r,legacy,thresholds);p=model.predict_proba(r['context'])[:,1] if len(r['pool']) else np.empty(0);z['contextual']=metric(r,apply_policy(r,p,cfg));results.append(z)
    cfg['test_opened']=True;cfg['diagnostic_test']=summarize(test,results)
    diagnostic=cfg['diagnostic_test']
    gains={k:v['contextual']-max(v['standard'],v['robust'],v['verified']) for k,v in diagnostic.items()}
    cfg['diagnostic_deltas_pp']=gains
    cfg['promotion_candidate']=bool(np.mean(list(gains.values()))>=1. and min(gains.values())>=-1.5 and all(v>=0 for k,v in gains.items() if k.startswith('real-')))
    if cfg['promotion_candidate']:
        # Portable tree structure only; not installed or loaded by Riffly.
        if args.family=='linear':
            scaler=model.named_steps['standardscaler'];head=model.named_steps['logisticregression']
            model_data={'family':'linear','mean':scaler.mean_.tolist(),'scale':scaler.scale_.tolist(),'coef':head.coef_[0].tolist(),'bias':float(head.intercept_[0])}
        else:
            model_data={'family':'tree','bias':float(model._baseline_prediction[0,0]),'trees':[[[float(n['value']),int(n['feature_idx']),float(n['num_threshold']),int(n['left']),int(n['right']),int(n['is_leaf']),int(n['missing_go_to_left'])] for n in iteration[0].nodes] for iteration in model._predictors]}
        (args.out/'model.json').write_text(json.dumps(model_data,separators=(',',':')),encoding='utf-8')
    (args.out/'report.json').write_text(json.dumps(cfg,indent=2),encoding='utf-8');print('TEST:',json.dumps(cfg['diagnostic_test']),flush=True)


if __name__=='__main__':main()
