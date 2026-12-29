"""Stereo note-evidence fusion benchmark, using exclusively the local paired corpus.

The joint waveform remains authoritative. Stereo views are admitted only when
the existing conservative direction estimator accepts two different sources.
Validation selects one bounded fusion policy; the test set is read after that.
Stress cases preserve their existing mono signal and add an attenuated stereo
difference from the original supplied stems: common-mode interference is
therefore a controlled simulation, not new independent commercial recordings.
"""
import json
from pathlib import Path
import numpy as np
import soundfile as sf
import torch
from dettato.transcriber import Transcriber
from transfer import Adapter, infer
from pitchnet import WORK, SR, decode
from riffly.metal_adapter import merge_evidence
from multitrack_spatial import old, robust, histograms
from multitrack_teacher import metric

D = WORK / 'real-two-guitars'
OUT = D / 'spatial-fusion'
C = D / 'teacher/cells'
S = D / 'stress-teacher'
CONDITIONS = ('clean', 'mild', 'strong')


def views(x, direction_policy):
    center = old(x, SR)
    if center is None:
        center = robust(histograms(x, SR), direction_policy)
    if center is None:
        return None
    parts = np.linalg.solve(np.stack([1-center, 1+center]), x.T)
    if not np.isfinite(parts).all():
        return None
    # Match the mean-channel scale (not peak/energy normalization that could
    # inflate a quiet residual into its own plausible guitar).
    return parts.astype(np.float32)


def setup(row, split, i, condition):
    tag = f'{split}-{i:03d}'
    x, sr = sf.read(D / row['path'] / 'mix.wav', dtype='float32')
    assert sr == SR and x.ndim == 2 and x.shape[1] == 2
    if condition == 'clean':
        cache, case = C, tag
        p = np.load(cache / f'{case}-v1.npy').astype(np.float32)
        params = (.45, .5, .25, .65)
    else:
        case = f'{tag}-{int(condition == "strong")}'
        cache = S / 'cells'
        mono, sr = sf.read(S / 'audio' / f'{case}.wav', dtype='float32')
        assert sr == SR and mono.ndim == 1 and len(mono) == len(x)
        side = (x[:, 0] - x[:, 1]) * (.5 * (.6 if condition == 'strong' else .85))
        x = np.stack((mono + side, mono - side), axis=-1)
        p = np.load(cache / f'{case}-new.npy').astype(np.float32)
        params = tuple(json.loads((S / 'frozen.json').read_text())['policy'])
    info = json.loads((cache / f'{case}.json').read_text())
    baseline, _ = merge_evidence(info['raw'], decode(p, info['duration'], *params[:2]), p, *params[2:])
    return x, info, p, baseline


def load_head(engine, path, device):
    head = Adapter(engine.channels).to(device)
    head.load_state_dict(torch.load(path, weights_only=True, map_location=device))
    return head.eval()


def rows(split, manifest, engine, heads, device, direction_policy):
    for i, row in enumerate(manifest['splits'][split]):
        for condition in CONDITIONS:
            tag = f'{split}-{i:03d}-{condition}'
            x, info, p, baseline = setup(row, split, i, condition)
            cache = OUT / f'{tag}.npz'
            if cache.exists():
                with np.load(cache) as data:
                    u = data['u'].astype(np.float32)
                u = u if u.size else None
            else:
                z = views(x, direction_policy)
                u = None
                if z is not None:
                    head = heads[0 if condition == 'clean' else 1]
                    with torch.no_grad():
                        q = [infer(engine, head, g, device) for g in z]
                    if any(v.shape != p.shape for v in q):
                        raise RuntimeError(f'Probability grid mismatch: {tag}')
                    u = np.maximum(*q)
                np.savez_compressed(cache, u=u.astype(np.float16) if u is not None else np.empty(0,np.float16))
            print('capture', tag, 'accepted', u is not None, flush=True)
            yield tag, condition, info, p, baseline, u


def fuse(row, policy, candidates=None):
    _, _, info, p, baseline, u = row
    if u is None:
        return baseline
    kind, weight, prune, add = policy
    # For unilateral confidence, retain the joint evidence as a floor.
    # A weighted maximum cannot lower evidence of a shared genuine attack.
    v = np.maximum(p, weight*u) if kind == 'max' else ((1-weight)*p + weight*u)
    if candidates is None:
        candidates = decode(v, info['duration'], .25, .4)
    return merge_evidence(baseline, candidates, v, prune, add)[0]


def summarize(results):
    return {condition: {key: round(100*float(np.mean([
        item[key]['f1'] for item in results if item['condition'] == condition
    ])), 3) for key in ('stable', 'joint', 'fused')} for condition in CONDITIONS}


def main():
    torch.set_num_threads(3)
    OUT.mkdir(exist_ok=True)
    manifest = json.loads((D / 'manifest.json').read_text())
    direction_policy = json.loads((D / 'spatial-metrics.json').read_text())['policy']
    device = torch.device('cuda')
    engine = Transcriber.from_pretrained('cuda')
    heads = [load_head(engine, WORK / 'transfer-head.pt', device),
             load_head(engine, S / 'head.pt', device)]
    # Only validation enters calibration. Centered/ambiguous inputs are identity.
    val = list(rows('validation', manifest, engine, heads, device, direction_policy))
    base = [metric(r[2], r[4]) for r in val]
    ranks = []
    for kind in ('max','blend'):
        for w in (.35,.55,.75,1.):
            prepared = []
            for r in val:
                p,u = r[3],r[5]
                if u is None:
                    prepared.append(None); continue
                v = np.maximum(p,w*u) if kind == 'max' else ((1-w)*p+w*u)
                prepared.append((v,decode(v,r[2]['duration'],.25,.4)))
            for prune in (0.,.2,.35):
                for add in (.35,.5,.65,.8,.95,1.1):
                    scores=[]
                    for r, prep, b in zip(val,prepared,base):
                        if prep is None:
                            scores.append(b);continue
                        v, ns=prep
                        out=merge_evidence(r[4],ns,v,prune,add)[0]
                        scores.append(metric(r[2],out))
                    # Avoid any aggregate loss in exact matched attacks, and
                    # require no material F1 regression in a condition.
                    if sum(s['hits'] for s in scores)<.98*sum(b['hits'] for b in base):continue
                    if any(np.mean([s['f1']-b['f1'] for r,s,b in zip(val,scores,base) if r[1]==c])<-.0075 for c in CONDITIONS):continue
                    ranks.append((float(np.mean([s['f1'] for s in scores])),(kind,w,prune,add)))
    identity=float(np.mean([b['f1'] for b in base]))
    score, policy=max(ranks,default=(identity,('max',.0,0.,1.1)))
    if score<identity:
        score,policy=identity,('max',.0,0.,1.1)
    frozen={'policy':policy,'validation_joint':identity,'validation_fused':score}
    print('FROZEN', frozen, flush=True)
    (OUT/'frozen.json').write_text(json.dumps(frozen,indent=2))
    results=[]
    for row in rows('test',manifest,engine,heads,device,direction_policy):
        tag,condition,info,p,baseline,u=row
        final=fuse(row,policy)
        z={'case':tag,'condition':condition,'accepted':u is not None,
           'stable':metric(info,info['raw']),'joint':metric(info,baseline),'fused':metric(info,final)}
        results.append(z)
        print('score',tag,{k:round(z[k]['f1']*100,2) for k in ('stable','joint','fused')},flush=True)
    (OUT/'test.json').write_text(json.dumps(results,indent=2))
    print('TEST',summarize(results),'accepted',sum(r['accepted'] for r in results),'/',len(results),flush=True)

if __name__ == '__main__':
    main()
