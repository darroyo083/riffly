"""Calibrate rapid repeated-attack recovery without changing original notes.

Uses previously captured local probability maps from two-guitar mixtures.
A nearby attack is only admitted if there are distinct local onset peaks and
a sufficiently deep valley between them. The 70 ms legacy exclusion remains
in effect for ambiguous events.
"""
import json
from bisect import bisect_left, bisect_right
from collections import defaultdict
from pathlib import Path
import numpy as np
from pitchnet import WORK, STEP, decode
from riffly.metal_adapter import merge_evidence, LOW, HIGH
from multitrack_teacher import metric

D=WORK/'real-two-guitars'
OUT=D/'rapid-attack'
C=D/'teacher/cells'
S=D/'stress-teacher'
CONDITIONS=('clean','mild','strong')


def peak(prob, time):
    i=round(time/STEP)
    lo=max(0,i-1);hi=min(len(prob),i+2)
    if lo>=hi:return -1,0.
    k=lo+int(np.argmax(prob[lo:hi]))
    return k,float(prob[k])


def separated(prob, first, second, valley):
    a,pa=peak(prob,first);b,pb=peak(prob,second)
    if a<0 or b<0 or abs(a-b)<3 or min(pa,pb)<.32:return False
    a,b=sorted((a,b))
    return float(np.min(prob[a+1:b]))<valley*min(pa,pb)


def recover(base, candidates, p, conf, valley, min_duration):
    by=defaultdict(list)
    result=[dict(n) for n in base]
    for n in base:by[n['pitch']].append(n['start'])
    for ts in by.values():ts.sort()
    for n in sorted(candidates,key=lambda n:-n.get('confidence',0)):
        t=n['start'];pitch=n['pitch'];j=pitch-LOW
        if not 0<=j<=HIGH-LOW:continue
        if n.get('confidence',0)<conf or n['end']-t<min_duration:continue
        i=round(t/STEP)
        if p[1,max(0,i-1):min(p.shape[1],i+6),j].max(initial=0)<.58:continue
        ts=by[pitch]
        nearby=ts[bisect_left(ts,t-.085):bisect_right(ts,t+.085)]
        # Supplement rapid repeats only; isolated candidates remain governed
        # by the existing model's calibrated precision/recall policy.
        if not nearby or min(abs(t-x) for x in nearby)<.028:continue
        if not all(separated(p[0,:,j],t,x,valley) for x in nearby):continue
        result.append(dict(n));ts.append(t);ts.sort()
    return sorted(result,key=lambda n:n['start'])


def cases(manifest, split):
    for i,_ in enumerate(manifest['splits'][split]):
        tag=f'{split}-{i:03d}'
        for condition in CONDITIONS:
            if condition=='clean':
                cache,case,kind=C,tag,'v1'
                params=(.45,.5,.25,.65)
            else:
                cache,case,kind=S/'cells',f'{tag}-{int(condition=="strong")}','new'
                params=tuple(json.loads((S/'frozen.json').read_text())['policy'])
            r=json.loads((cache/f'{case}.json').read_text())
            p=np.load(cache/f'{case}-{kind}.npy').astype(np.float32)
            base=merge_evidence(r['raw'],decode(p,r['duration'],*params[:2]),p,*params[2:])[0]
            cand=decode(p,r['duration'],.25,.25,min_gap=.028)
            yield (tag,condition,r,p,base,cand)


def main():
    OUT.mkdir(exist_ok=True)
    m=json.loads((D/'manifest.json').read_text())
    val=list(cases(m,'validation'))
    base=[metric(r,b) for _,_,r,p,b,c in val]
    identity=float(np.mean([b['f1'] for b in base]));ranks=[]
    for conf in (.40,.50,.60,.70,.80,.90):
        for valley in (.25,.45,.65,.85):
            for duration in (.025,.04,.055):
                z=[metric(r,recover(b,c,p,conf,valley,duration)) for _,_,r,p,b,c in val]
                if any(np.mean([s['f1']-q['f1'] for row,s,q in zip(val,z,base) if row[1]==c])<-.004 for c in CONDITIONS):continue
                ranks.append((float(np.mean([s['f1'] for s in z])),(conf,valley,duration)))
    score,policy=max(ranks,default=(identity,(1.1,.2,.04)))
    if score<=identity:score,policy=identity,(1.1,.2,.04)
    frozen={'policy':policy,'validation_joint':identity,'validation_fused':score}
    print('FROZEN',frozen,flush=True)
    (OUT/'frozen.json').write_text(json.dumps(frozen,indent=2))
    results=[]
    for tag,condition,r,p,b,c in cases(m,'test'):
        z={'case':tag,'condition':condition,'joint':metric(r,b),'rapid':metric(r,recover(b,c,p,*policy))}
        results.append(z)
    (OUT/'test.json').write_text(json.dumps(results,indent=2))
    for cond in CONDITIONS:
        rr=[r for r in results if r['condition']==cond]
        print(cond,{k:round(100*float(np.mean([r[k]['f1'] for r in rr])),3) for k in ('joint','rapid')},'added',sum(r['rapid']['predicted']-r['joint']['predicted'] for r in rr),'hits',sum(r['rapid']['hits']-r['joint']['hits'] for r in rr),flush=True)

if __name__=='__main__':main()
