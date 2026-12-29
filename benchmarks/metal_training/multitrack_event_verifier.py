"""Event-level cross-domain verifier for local guitar transcription.

Training uses exact local controlled mixtures plus annotated real regions,
never the reserved test recordings. No score, title or recording identity is
an inference feature. The candidate pool consists only of acoustic detections.
The validation artists/mixtures choose model and confidence thresholds.
"""
import json, math, time
from pathlib import Path
from bisect import bisect_left,bisect_right
from collections import defaultdict
import numpy as np
import torch
from dettato import Dettato
from sklearn.ensemble import HistGradientBoostingClassifier
from scipy.fft import rfft
from transfer import Adapter, capture
from expanded_capture import pair, pack
from expanded_head import model_maps
from tta import input_clip
from pitchnet import WORK,DATA,SR,STEP,LOW,HIGH,decode
from riffly.metal_adapter import merge_evidence
from multitrack_teacher import reference,raw_notes

D=WORK/'real-two-guitars'
S=D/'stress-teacher'
C=D/'teacher/cells'
E=WORK/'expanded'
OUT=D/'event-verifier'
CONDITIONS=('clean','mild','strong')
SEED=81291


def maps_both(engine,heads,x,device):
    with torch.no_grad():
        h,b=capture(engine,x)
        xx=h.reshape(-1,h.shape[-1]);bb=b.reshape(-1,2)
        out=[[],[]]
        for i in range(0,len(xx),16000):
            sl=slice(i,i+16000);inputs=(torch.from_numpy(xx[sl]).to(device).float(),torch.from_numpy(bb[sl]).to(device).float())
            for head,buf in zip(heads,out):
                logits,_=head(*inputs);buf.append(logits.cpu().numpy())
        return [pack(b,np.concatenate(z).reshape(b.shape),engine.hop,len(x)/SR) for z in out]


def merge_base(raw,p,q,duration,condition,policy):
    v1=merge_evidence(raw,decode(p,duration,.45,.5),p,.25,.65)[0]
    robust=merge_evidence(raw,decode(q,duration,*policy[:2]),q,*policy[2:])[0]
    return v1,robust,v1 if condition in ('clean','real') else robust


def candidates(raw,base,p,q,duration):
    pool=[dict(n) for n in base if LOW<=n['pitch']<=HIGH];kind=[1]*len(pool)
    by=defaultdict(list)
    for n in pool:by[n['pitch']].append(n['start'])
    for a in by.values():a.sort()
    extra=decode(p,duration,.15,.23,min_gap=.035)+decode(q,duration,.15,.23,min_gap=.035)
    extra.extend(dict(n,confidence=.4) for n in raw if LOW<=n['pitch']<=HIGH)
    for n in sorted(extra,key=lambda n:-n.get('confidence',0)):
        t=n['start'];ts=by[n['pitch']]
        if bisect_right(ts,t+.036)>bisect_left(ts,t-.036) or n['end']-t<.027:continue
        pool.append(dict(n));kind.append(0);ts.append(t);ts.sort()
    return pool,np.array(kind,np.int8)


def features(pool,kind,p,q,x):
    ts=np.array([n['start'] for n in pool]);js=np.array([int(n['pitch'])-LOW for n in pool]);ii=np.rint(ts/STEP).astype(int);dur=np.array([n['end']-n['start'] for n in pool])
    N=len(pool);fs=[kind,(js-np.median(js))/64,js/64,np.minimum(dur,1),np.log1p(20*dur)]
    if not N:return np.zeros((0,1),np.float32)
    for prob in (p,q):
        T,P=prob.shape[1:]
        def sample(c,j,offset):
            t=ii[:,None]+np.asarray(offset)[None,:];pitch=js+j
            return prob[c,np.clip(t,0,T-1),np.clip(pitch,0,P-1)[:,None]]*((t>=0)&(t<T)&(pitch[:,None]>=0)&(pitch[:,None]<P))
        for c in (0,1):
            for start,end in ((-10,-3),(-2,3),(-5,6),(0,9),(9,20),(-20,-8)):
                a=sample(c,0,range(start,end));fs.extend((a.max(1),a.mean(1)))
            a=sample(c,0,range(-6,7));fs.extend(((a.argmax(1)-6)/6,(a>.4).mean(1)))
            for j in (-24,-19,-12,-7,-5,-1,1,5,7,12,19,24):
                fs.append(sample(c,j,range(-3,6)).max(1))
            instant=prob[c,np.clip(ii,0,T-1),:]
            fs.extend((instant.max(1),instant.mean(1),(instant>.35).mean(1),(instant>sample(c,0,[0])).mean(1)))
    # Pitch-local acoustic harmonic contrast relative to neighbouring bins.
    # Three short spectral windows distinguish coherent attacks from sustained
    # harmonics and interference; use only the same supplied audio.
    nfft=4096;win=np.hanning(nfft).astype(np.float32)
    x=x/max(1e-6,float(np.sqrt(np.mean(x*x))))
    x=np.pad(x,(nfft//2,nfft//2));f0=440*2**((js+LOW-69)/12);k=np.rint(f0[:,None]*np.arange(1,7)[None,:]*nfft/SR).astype(int);valid=(k>=3)&(k<nfft//2-5);k=np.clip(k,3,nfft//2-6)
    spectra=[]
    for delta in (-.06,.02,.10):
        allz=[]
        for a in range(0,N,128):
            sl=slice(a,a+128);cent=np.clip(np.rint((ts[sl]+delta)*SR).astype(int),0,len(x)-nfft)
            spec=np.abs(rfft(x[cent[:,None]+np.arange(nfft)[None,:]]*win,axis=1,workers=2)).astype(np.float32)
            ix=k[sl];row=np.arange(len(cent))[:,None,None]
            peak=spec[row,ix[:,:,None]+np.arange(-1,2)[None,None,:]].max(2)
            flank=spec[row,ix[:,:,None]+np.array([-3,-2,2,3])[None,None,:]].mean(2)
            norm=np.sqrt(np.mean(spec**2,axis=1,keepdims=True)).clip(.001)
            allz.append(np.concatenate([np.log1p(peak/norm)*valid[sl],np.log((peak+norm*.05)/(flank+norm*.05)).clip(-5,5)*valid[sl]],axis=1))
        z=np.concatenate(allz);spectra.append(z);fs.extend(z.T)
    fs.extend((spectra[1]-spectra[0]).T);fs.extend((spectra[2]-spectra[1]).T)
    # Local polyphonic note/timing context; no absolute song time or ID.
    sorted_t=np.sort(ts);fs.extend([(np.searchsorted(sorted_t,ts+.05)-np.searchsorted(sorted_t,ts-.05))/10,(np.searchsorted(sorted_t,ts+.25)-np.searchsorted(sorted_t,ts-.25))/30])
    return np.stack(fs,axis=1).astype(np.float32)


def create_row(tag,condition,r,p,q,x,policy,regions=None):
    raw=r['raw'];duration=r['duration'];v1,robust,base=merge_base(raw,p,q,duration,condition,policy);pool,kind=candidates(raw,base,p,q,duration)
    X=features(pool,kind,p,q,x)
    if regions is None:
        inside=lambda n:.25<=n['start']<duration-.10
    else:
        inside=lambda n:any(z['start']<=n['start']<z['end'] for z in regions)
    mask=np.array([inside(n) for n in pool],dtype=bool)
    pool=[n for n,ok in zip(pool,mask) if ok];kind=kind[mask];X=X[mask];ref=[n for n in r['reference'] if inside(n)]
    y=np.zeros(len(pool),np.int8)
    for _,j in pair(ref,pool,.05):y[j]=1
    return dict(tag=tag,condition=condition,ref=ref,raw=[n for n in raw if inside(n)],v1=[n for n in v1 if inside(n)],robust=[n for n in robust if inside(n)],base=[n for n in base if inside(n)],pool=pool,kind=kind,X=X,y=y)


def save_row(row,path):
    np.savez_compressed(path.with_suffix('.npz'),X=row['X'],y=row['y'],kind=row['kind'])
    path.write_text(json.dumps({k:v for k,v in row.items() if k not in ('X','y','kind')}))


def load_row(path):
    with np.load(path.with_suffix('.npz')) as z:
        return dict(json.loads(path.read_text()),**{k:z[k] for k in ('X','y','kind')})


def controlled(split,m,engine,heads,pipe,device,policy):
    for i,rec in enumerate(m['splits'][split]):
        tag=f'{split}-{i:03d}'
        for cond in CONDITIONS:
            f=OUT/f'{tag}-{cond}.json'
            if f.exists():
                yield load_row(f);continue
            if cond=='clean':
                source=D/rec['path']/'mix.wav';cache,case=C,tag
            else:
                case=f'{tag}-{int(cond=="strong")}';source=S/'audio'/f'{case}.wav';cache=S/'cells'
            x=input_clip(source)
            if split=='train':
                ref,z=reference(D/rec['path'])
                r={'reference':ref,'duration':z['duration'],'raw':raw_notes(pipe,source,z['duration'])}
                p,q=maps_both(engine,heads,x,device)
            else:
                r=json.loads((cache/f'{case}.json').read_text())
                p=np.load(cache/f'{case}-v1.npy').astype(np.float32)
                if cond=='clean':
                    from transfer import infer
                    with torch.no_grad():q=infer(engine,heads[1],x,device)
                else:q=np.load(cache/f'{case}-new.npy').astype(np.float32)
            row=create_row(f.stem,cond,r,p,q,x,policy);save_row(row,f)
            print('controlled',f.stem,len(row['pool']),int(row['y'].sum()),flush=True)
            yield row


def real(split,manifest,engine,head,device,policy):
    for i,(name,meta) in enumerate(manifest.items()):
        if meta['split']!=split:continue
        f=OUT/f'real-{split}-{i:02}.json'
        if f.exists():yield load_row(f);continue
        x=input_clip(DATA/'multi-metal'/f'{name}.stem.wav')
        d=json.loads((E/'mix-verifier'/f'{name}-events.json').read_text())
        raw=json.loads((DATA/'multi-metal'/f'{name}.raw.json').read_text())
        r={'reference':d['reference'],'raw':raw,'duration':len(x)/SR}
        p=np.load(E/'mix-maps'/f'{name}-stem.npy').astype(np.float32)
        with torch.no_grad():q=model_maps(engine,head,x,device)
        row=create_row(f.stem,'real',r,p,q,x,policy,meta['regions']);save_row(row,f)
        print('real',f.stem,len(row['pool']),int(row['y'].sum()),flush=True);yield row


def predict(row,prob,thresholds):
    out=[];by=defaultdict(list)
    for i in np.argsort(-prob):
        n=row['pool'][i];t=n['start'];ts=by[n['pitch']]
        if prob[i]<thresholds[0 if row['kind'][i] else 1]:continue
        if bisect_right(ts,t+.032)>bisect_left(ts,t-.032):continue
        ts.append(t);ts.sort();out.append(n)
    out.extend(n for n in row['base'] if not LOW<=n['pitch']<=HIGH)
    return sorted(out,key=lambda n:n['start'])


def metric(row,notes):
    h=len(pair(row['ref'],notes,.05));return {'hits':h,'reference':len(row['ref']),'predicted':len(notes),'f1':2*h/max(1,len(row['ref'])+len(notes))}


def fit(rows,real_weight):
    rows=[r for r in rows if len(r['y']) and (real_weight>0 or r['condition']!='real')]
    x=np.concatenate([r['X'] for r in rows]);y=np.concatenate([r['y'] for r in rows])
    nc=sum(r['condition']!='real' for r in rows);nr=len(rows)-nc
    w=np.concatenate([np.full(len(r['y']),((real_weight/max(1,nr)) if r['condition']=='real' else ((1-real_weight)/nc))/len(r['y'])) for r in rows]);w/=w.mean()
    m=HistGradientBoostingClassifier(max_iter=130,learning_rate=.065,max_leaf_nodes=15,min_samples_leaf=45,l2_regularization=4,early_stopping=False,random_state=SEED)
    m.fit(x,y,sample_weight=w);return m


def select(val,probs):
    base=[metric(r,r['base']) for r in val];rank=[]
    for a in (.0,.05,.10,.15,.20,.25,.3,.4,.5):
        for b in (.35,.45,.55,.65,.75,.85,.95,1.1):
            results=[metric(r,predict(r,p,(a,b))) for r,p in zip(val,probs)]
            diffs={c:float(np.mean([s['f1']-z['f1'] for r,s,z in zip(val,results,base) if r['condition']==c])) for c in (*CONDITIONS,'real')}
            if min(diffs.values())<-.012:continue
            if any(sum(s['hits'] for r,s in zip(val,results) if r['condition']==c)<.97*sum(z['hits'] for r,z in zip(val,base) if r['condition']==c) for c in (*CONDITIONS,'real')):continue
            score=.55*diffs['real']+.15*sum(diffs[c] for c in CONDITIONS)
            rank.append((score,(a,b),diffs))
    return max(rank,key=lambda z:z[0]) if rank else (0.,(0.,1.1),{})


def portable(m):
    return {'bias':float(m._baseline_prediction[0,0]),'trees':[[[float(n['value']),int(n['feature_idx']),float(n['num_threshold']),int(n['left']),int(n['right']),int(n['is_leaf']),int(n['missing_go_to_left'])] for n in iteration[0].nodes] for iteration in m._predictors]}


def main():
    torch.set_num_threads(3);OUT.mkdir(exist_ok=True)
    m=json.loads((D/'manifest.json').read_text());real_manifest=json.loads((E/'real-manifest-calibrated.json').read_text());policy=json.loads((S/'frozen.json').read_text())['policy']
    device=torch.device('cuda');pipe=Dettato.from_pretrained('cuda');engine=pipe.transcriber;heads=[]
    for path in (WORK/'transfer-head.pt',S/'head.pt'):
        head=Adapter(engine.channels).to(device);head.load_state_dict(torch.load(path,weights_only=True,map_location=device));heads.append(head.eval())
    train=list(controlled('train',m,engine,heads,pipe,device,policy))+list(real('train',real_manifest,engine,heads[1],device,policy))
    val=list(controlled('validation',m,engine,heads,pipe,device,policy))+list(real('validation',real_manifest,engine,heads[1],device,policy))
    options=[]
    for weight in (.0,.35,.60,.8):
        model=fit(train,weight);probs=[model.predict_proba(r['X'])[:,1] for r in val];cfg=select(val,probs)
        print('validation',weight,cfg,flush=True);options.append((cfg,weight,model))
    cfg,w,model=max(options,key=lambda z:z[0][0]);score,th,diffs=cfg
    frozen={'gain':score,'thresholds':th,'real_weight':w,'validation':diffs}
    (OUT/'frozen.json').write_text(json.dumps(frozen,indent=2));(OUT/'model.json').write_text(json.dumps(portable(model),separators=(',',':')))
    print('FROZEN',frozen,flush=True)
    results=[]
    for row in list(controlled('test',m,engine,heads,pipe,device,policy))+list(real('test',real_manifest,engine,heads[1],device,policy)):
        pred=predict(row,model.predict_proba(row['X'])[:,1],th) if score>0 else row['base']
        result={'case':row['tag'],'condition':row['condition'],**{k:metric(row,n) for k,n in [('stable',row['raw']),('v1',row['v1']),('robust',row['robust']),('base',row['base']),('verified',pred)]}}
        results.append(result);print('test',row['tag'],{k:round(result[k]['f1']*100,2) for k in ('stable','base','verified')},flush=True)
    (OUT/'test.json').write_text(json.dumps(results,indent=2))
    for cond in (*CONDITIONS,'real'):
        rows=[r for r in results if r['condition']==cond]
        print(cond,{k:round(float(np.mean([r[k]['f1'] for r in rows]))*100,3) for k in ('stable','v1','robust','base','verified')},flush=True)

if __name__=='__main__':main()
