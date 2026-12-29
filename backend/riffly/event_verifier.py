"""Optional local acoustic note-event verifier.

Uses two frozen guitar heads, their short-time probability context, and
harmonic acoustic evidence from the user's audio. Never accesses references
or the network during inference; preserves Dettato original notes.
"""
from pathlib import Path
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from fractions import Fraction
import hashlib
import json
import math
import numpy as np
from .metal_adapter import LOW, HIGH, STEP, decode, merge_evidence

SR = 22050
FEATURE_COUNT = 187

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
    from scipy.fft import rfft
    ts=np.array([n['start'] for n in pool]);js=np.array([int(n['pitch'])-LOW for n in pool]);ii=np.rint(ts/STEP).astype(int);dur=np.array([n['end']-n['start'] for n in pool])
    N=len(pool)
    if not N:return np.zeros((0, FEATURE_COUNT),np.float32)
    fs=[kind,(js-np.median(js))/64,js/64,np.minimum(dur,1),np.log1p(20*dur)]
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


def predict(row,prob,thresholds):
    out=[];by=defaultdict(list)
    for i in np.argsort(-prob):
        n=row['pool'][i];t=n['start'];ts=by[n['pitch']]
        if prob[i]<thresholds[0 if row['kind'][i] else 1]:continue
        if bisect_right(ts,t+.032)>bisect_left(ts,t-.032):continue
        ts.append(t);ts.sort();out.append(n)
    out.extend(n for n in row['base'] if not LOW<=n['pitch']<=HIGH)
    return sorted(out,key=lambda n:n['start'])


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



def bundle(directory):
    """Validate all three local model artifacts against a versioned descriptor."""
    from .metal_adapter import bundle as metal_bundle
    if directory is None:
        return None
    d = Path(directory)
    standard, robust = metal_bundle(d), metal_bundle(d, "robust")
    if standard is None or robust is None or standard[1]["version"] != 1:
        return None
    try:
        config = json.loads((d / "metal-verifier.json").read_text(encoding="utf-8-sig"))
        path = d / "metal-verifier-trees.json"
        if path.stat().st_size > 2_000_000:
            return None
        payload = path.read_bytes()
        hashes = (hashlib.sha256(payload).hexdigest(),
                  hashlib.sha256(standard[0].read_bytes()).hexdigest(),
                  hashlib.sha256(robust[0].read_bytes()).hexdigest())
        if config["version"] != 1 or config["features"] != FEATURE_COUNT or hashes != (
                config["tree_sha256"], config["standard_sha256"], config["robust_sha256"]):
            return None
        a, b = map(float, config["thresholds"])
        if not (0 <= a <= 1 and 0 <= b <= 1):
            return None
        model = json.loads(payload)
        if not math.isfinite(float(model["bias"])) or not 1 <= len(model["trees"]) <= 200:
            return None
        for tree in model["trees"]:
            if not 1 <= len(tree) <= 127:
                return None
            for i, node in enumerate(tree):
                if len(node) != 7 or not all(math.isfinite(float(v)) for v in node):
                    return None
                v, feature, threshold, left, right, leaf, missing = node
                if leaf not in (0, 1) or missing not in (0, 1):
                    return None
                if not leaf and not (int(feature) == feature and 0 <= feature < FEATURE_COUNT
                    and int(left) == left and int(right) == right and i < left < len(tree) and i < right < len(tree)):
                    return None
        return standard, robust, model, (a, b)
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return None


def probability_maps(x, standard, robust):
    import torch
    from torch import nn
    from scipy.signal import resample_poly
    from dettato.transcriber import Transcriber
    from dettato.transcriber.frontend import PITCH_LO, SR as DET_SR
    if not torch.cuda.is_available():
        raise RuntimeError("The note verifier requires CUDA")
    device = torch.device("cuda")
    torch.set_num_threads(3)
    engine = Transcriber.from_pretrained("cuda")

    class Adapter(nn.Module):
        def __init__(self, width):
            super().__init__()
            self.residual = nn.Sequential(nn.LayerNorm(width), nn.Linear(width, 64),
                                          nn.SiLU(), nn.Dropout(.12), nn.Linear(64, 2))
        def forward(self, h, b):
            return b + 2.5 * torch.tanh(self.residual(h))

    heads = []
    for weight in (standard[0], robust[0]):
        head = Adapter(engine.channels).to(device)
        head.load_state_dict(torch.load(weight, weights_only=True, map_location=device))
        heads.append(head.eval())

    def segment(samples):
        length = len(samples) / SR
        if SR != DET_SR:
            ratio = Fraction(DET_SR, SR)
            samples = resample_poly(samples, ratio.numerator, ratio.denominator).astype(np.float32)
        with torch.no_grad():
            maps, taps = engine.run(samples, hop_frac=.5, batch=1, taps=('hidden',), buf_device='cpu')
            h = taps['hidden'].numpy()
            base = np.stack([np.maximum(maps['onset'], maps['onset2']),
                             np.maximum(maps['frame'], maps['frame2'])], axis=-1).astype(np.float32)
            base = np.clip(base, 1e-4, 1-1e-4)
            base = np.log(base/(1-base)).astype(np.float16)
            xx, bb = h.reshape(-1,h.shape[-1]), base.reshape(-1,2)
            result = [[], []]
            for i in range(0,len(xx),16000):
                sl = slice(i,i+16000)
                args = (torch.from_numpy(xx[sl]).to(device).float(),
                        torch.from_numpy(bb[sl]).to(device).float())
                for head, values in zip(heads,result):
                    values.append(torch.sigmoid(head(*args)).cpu().numpy())
        output=[]
        for values in result:
            p=np.concatenate(values).reshape(base.shape).transpose(2,0,1)[:,:,LOW-PITCH_LO:HIGH-PITCH_LO+1]
            if abs(engine.hop-STEP)>.0001:
                old=np.arange(p.shape[1])*engine.hop
                new=np.arange(max(1,math.ceil(length/STEP)))*STEP
                p=np.stack([np.stack([np.interp(new,old,ch[:,i]) for i in range(ch.shape[1])],1) for ch in p]).astype(np.float32)
            output.append(p)
        return output

    if len(x) <= 30*SR:
        p,q=segment(x)
    else:
        frames=max(1,math.ceil(len(x)/SR/STEP))
        p,q=[np.zeros((2,frames,HIGH-LOW+1),np.float32) for _ in range(2)]
        width,pad,sample=1200,120,round(STEP*SR)
        for a in range(0,frames,width):
            b=min(frames,a+width);lo=max(0,a-pad);hi=min(frames,b+pad)
            u,v=segment(x[lo*sample:min(len(x),hi*sample)])
            p[:,a:b,:]=u[:,a-lo:a-lo+b-a,:]
            q[:,a:b,:]=v[:,a-lo:a-lo+b-a,:]
    # The frozen verifier was calibrated on float16 cached maps.
    return p.astype(np.float16).astype(np.float32),q.astype(np.float16).astype(np.float32)


def run(audio_path, baseline_path, model_dir):
    import soundfile as sf
    from scipy.signal import resample_poly
    found = bundle(model_dir)
    if found is None:
        raise RuntimeError("Missing or invalid local note verifier bundle")
    standard,robust,model,thresholds=found
    path=Path(baseline_path)
    data=json.loads(path.read_text(encoding="utf-8"))
    raw=data["notes"]
    x,sr=sf.read(audio_path,dtype="float32",always_2d=True)
    x=x.mean(1)
    if sr!=SR:
        ratio=Fraction(SR,sr)
        x=resample_poly(x,ratio.numerator,ratio.denominator).astype(np.float32)
    duration=len(x)/SR
    p,q=probability_maps(x,standard,robust)
    base=merge_evidence(raw,decode(p,duration,.45,.5),p,.25,.65)[0]
    pool,kind=candidates(raw,base,p,q,duration)
    X=features(pool,kind,p,q,x)
    if not len(pool) or not np.isfinite(X).all():
        raise RuntimeError("Invalid local note verifier evidence")
    notes=predict({"pool":pool,"kind":kind,"base":base},probability(model,X),thresholds)
    if not notes or len(notes)>18000:
        raise RuntimeError("Note verifier produced an invalid note count")
    key=lambda n:(n["pitch"],n["start"],n["end"])
    before,after=Counter(map(key,raw)),Counter(map(key,notes))
    data["original_notes"]=raw
    data["notes"]=notes
    data["metal_report"]={"added":sum((after-before).values()),
                          "removed":sum((before-after).values()),
                          "version":4,"variant":"verified"}
    pending=path.with_suffix(".metal.tmp")
    pending.write_text(json.dumps(data),encoding="utf-8")
    pending.replace(path)
