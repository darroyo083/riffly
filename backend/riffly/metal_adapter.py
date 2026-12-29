"""Experimental learned guitar detector adapter (local inference only).

A small residual head over frozen Dettato hidden representations. The model
bundle is produced by benchmarks/metal_training/transfer.py. The optional
adapter never accesses external media, and it preserves original detections.
"""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from pathlib import Path
import hashlib
import json
import math
import sys

LOW, HIGH = 28, 91
STEP = 220 / 22050
WEIGHT_NAME = 'metal-adapter-v1.pt'
CONFIG_NAME = 'metal-adapter-v1.json'


def bundle(model_dir, variant="standard"):
    if model_dir is None:
        return None
    directory = Path(model_dir)
    if variant not in ("standard", "robust"):
        return None
    weights = directory / ("metal-adapter-robust.pt" if variant == "robust" else WEIGHT_NAME)
    if not weights.is_file():
        return None
    candidates = ((3, 'metal-adapter-robust.json'),) if variant == 'robust' else ((2, 'metal-adapter-v2.json'), (1, CONFIG_NAME))
    for version, filename in candidates:
        config_path = directory / filename
        if not config_path.is_file():
            continue
        try:
            config = json.loads(config_path.read_text(encoding='utf-8-sig'))
            if config['version'] != version or config['channels'] != 368:
                continue
            if hashlib.sha256(weights.read_bytes()).hexdigest() != config['weights_sha256']:
                continue
            threshold, active, prune, add = (float(config[k]) for k in ('threshold','active','prune','add'))
            if not (0 < threshold < 1 and 0 < active < 1 and
                    0 <= prune < (.7 if version == 2 else .5) and
                    (.25 if version in (2, 3) else .5) <= add <= 1.1):
                continue
            if version == 2 and config.get('shifts') != [-5, -2, 2, 5]:
                continue
            if version == 3 and config.get('variant') != 'robust':
                continue
            return weights, config
        except (OSError, ValueError, TypeError, KeyError):
            continue
    return None


def restore_view(prob, ratio, shift, frames):
    """Undo a resampling view in pitch and physical time coordinates."""
    import numpy as np
    out = np.zeros((2, frames, HIGH-LOW+1), np.float32)
    old = np.arange(prob.shape[1])*STEP
    new = np.arange(frames)*STEP/ratio
    for p in range(HIGH-LOW+1):
        q = p+shift
        if 0 <= q < prob.shape[2]:
            for c in range(2):
                out[c,:,p] = np.interp(new,old,prob[c,:,q],left=0,right=0)
    return out


def average_views(base, views):
    """Average available pitch views without penalizing out-of-range edges."""
    import numpy as np
    total=base.astype(np.float32,copy=True)
    count=np.ones(base.shape[2],dtype=np.float32)
    for shift, view in views:
        if view.shape != total.shape:
            raise ValueError('Transposed probability shape mismatch')
        mask=np.ones(base.shape[2],dtype=np.float32)
        if shift>0:mask[-shift:]=0
        elif shift<0:mask[:-shift]=0
        total += view*mask[None,None,:]
        count += mask
    return total/count[None,None,:]


def support(prob, note):
    p = int(note['pitch']) - LOW
    if not 0 <= p <= HIGH - LOW:
        return 0., 0.
    i = round(float(note['start']) / STEP)
    a, b = max(0, i - 5), min(prob.shape[1], i + 6)
    if a >= b:
        return 0., 0.
    return float(prob[0, a:b, p].max()), float(prob[1, max(0, i-2):min(prob.shape[1], i+13), p].max(initial=0))


def merge_evidence(base, alternative, prob, prune=.25, add=.65):
    """Frozen validation-selected policy: preserve pitches and timing, prune/add attacks only."""
    by_pitch = defaultdict(list)
    for note in base:
        by_pitch[note['pitch']].append(note['start'])
    for times in by_pitch.values():
        times.sort()
    result = []
    for note in base:
        o, f = support(prob, note)
        if prune and o < prune and f < prune and LOW <= note['pitch'] <= HIGH:
            continue
        result.append(dict(note))
    removed = len(base) - len(result)
    if add <= 1:
        for note in sorted(alternative, key=lambda n: -n.get('confidence', 0)):
            _, frame = support(prob, note)
            times = by_pitch[note['pitch']]
            t = note['start']
            if (note.get('confidence', 0) < add or frame < .55 or note['end']-t < .06 or
                    bisect_right(times,t+.07) > bisect_left(times,t-.07)):
                continue
            result.append(dict(note))
            times.append(t); times.sort()
    return sorted(result, key=lambda n: n['start']), {'removed': removed, 'added': len(result) - len(base) + removed}


def decode(pred,duration,threshold,active,min_gap=.05):
    import numpy as np
    onset,frame=pred;T=onset.shape[0];notes=[];gap=max(2,round(min_gap/STEP))
    for j in range(HIGH-LOW+1):
        o=onset[:,j];f=frame[:,j]
        maxima=np.flatnonzero((o>=threshold)&(o>=np.r_[0,o[:-1]])&(o>=np.r_[o[1:],0]))
        chosen=[]
        for i in sorted(maxima,key=lambda i:-o[i]):
            if all(abs(i-k)>=gap for k in chosen) and max(f[max(0,i-1):min(T,i+4)],default=0)>=active*.7:chosen.append(int(i))
        chosen.sort()
        for k,i in enumerate(chosen):
            end_limit=chosen[k+1] if k+1<len(chosen) else T;end=min(end_limit,i+3)
            while end<end_limit and end<T:
                if max(f[end:min(T,end+3)],default=0)<active:break
                end+=1
            t=i*STEP;stop=min(duration,max(t+.015,end*STEP))
            if t<duration and stop>t:notes.append({'pitch':j+LOW,'start':t,'end':stop,'confidence':float(o[i])})
    return sorted(notes,key=lambda n:n['start'])


def infer(audio_path, weights, config):
    import numpy as np
    import soundfile as sf
    import torch
    from torch import nn
    from scipy.signal import resample_poly
    from fractions import Fraction
    from dettato.transcriber import Transcriber
    from dettato.transcriber.frontend import PITCH_LO, SR as DET_SR

    class Adapter(nn.Module):
        def __init__(self,width):
            super().__init__();self.residual=nn.Sequential(nn.LayerNorm(width),nn.Linear(width,64),nn.SiLU(),nn.Dropout(.12),nn.Linear(64,2))
        def forward(self,h,b):return b+2.5*torch.tanh(self.residual(h))

    if not torch.cuda.is_available():raise RuntimeError('Metal adapter requires CUDA')
    device=torch.device('cuda');torch.set_num_threads(3)
    engine=Transcriber.from_pretrained('cuda')
    head=Adapter(engine.channels).to(device);head.load_state_dict(torch.load(weights,weights_only=True,map_location=device));head.eval()
    x,sr=sf.read(audio_path,dtype='float32',always_2d=True);x=x.mean(1)
    # Match the experimental evaluation preprocessing exactly.
    if sr!=22050:
        q=Fraction(22050,sr);x=resample_poly(x,q.numerator,q.denominator).astype(np.float32)
    duration=len(x)/22050
    def predict(samples):
        length=len(samples)/22050
        if DET_SR!=22050:
            q=Fraction(DET_SR,22050);samples=resample_poly(samples,q.numerator,q.denominator).astype(np.float32)
        with torch.no_grad():
            maps,taps=engine.run(samples,hop_frac=.5,batch=1,taps=('hidden',),buf_device='cpu')
            h=taps['hidden'].numpy();base=np.stack([np.maximum(maps['onset'],maps['onset2']),np.maximum(maps['frame'],maps['frame2'])],axis=-1)
            base=np.clip(base,1e-4,1-1e-4);base=np.log(base/(1-base)).astype(np.float16)
            xx=h.reshape(-1,h.shape[-1]);bb=base.reshape(-1,2);out=[]
            for i in range(0,len(xx),16000):
                z=slice(i,i+16000);logits=head(torch.from_numpy(xx[z]).to(device).float(),torch.from_numpy(bb[z]).to(device).float());out.append(torch.sigmoid(logits).cpu().numpy())
            result=np.concatenate(out).reshape(base.shape).transpose(2,0,1)[:,:,LOW-PITCH_LO:HIGH-PITCH_LO+1]
            if abs(engine.hop-STEP)>.0001:
                old=np.arange(result.shape[1])*engine.hop;new=np.arange(max(1,math.ceil(length/STEP)))*STEP
                result=np.stack([np.stack([np.interp(new,old,ch[:,p]) for p in range(ch.shape[1])],axis=1) for ch in result]).astype(np.float32)
            return result
    result=predict(x)
    if config.get('version') == 2:
        result=result.astype(np.float16).astype(np.float32)
        frames=result.shape[1]
        def shifted():
            for shift in config['shifts']:
                ratio=Fraction(2**(shift/12)).limit_denominator(512)
                y=resample_poly(x,ratio.denominator,ratio.numerator).astype(np.float32)
                prob=predict(y)
                restored=restore_view(prob,float(ratio),shift,frames)
                yield shift, restored.astype(np.float16).astype(np.float32)
        result=average_views(result,shifted())
    return decode(result,duration,float(config['threshold']),float(config['active'])),result


def main(audio,baseline_path,model_dir,variant="standard"):
    if variant == "verified":
        from .event_verifier import run
        return run(audio, baseline_path, model_dir)
    found=bundle(model_dir,variant)
    if found is None:raise RuntimeError('Missing or invalid local adapter bundle')
    weights,config=found;path=Path(baseline_path);data=json.loads(path.read_text(encoding='utf-8'));base=data['notes']
    alternative,prob=infer(audio,weights,config)
    notes,report=merge_evidence(base,alternative,prob,float(config['prune']),float(config['add']))
    if not notes or len(notes)>18000:raise RuntimeError('Adapter produced an invalid note count')
    data['original_notes']=base;data['notes']=notes;data['metal_report']={**report,'version':config['version'],'variant':variant}
    pending=path.with_suffix('.metal.tmp');pending.write_text(json.dumps(data),encoding='utf-8');pending.replace(path)

if __name__=='__main__':main(*sys.argv[1:])
