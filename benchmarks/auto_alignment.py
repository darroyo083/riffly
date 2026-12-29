"""Optional global timing calibration for user-supplied local references.

Estimates one affine transform on even pitch classes only. No note-by-note
warping, track reconstruction, or per-variant alignment is performed. Different
editions and missing sections remain mismatches, not corrections.
"""
from collections import defaultdict
import math

import numpy as np


def estimate_affine(reference, predicted, *, max_offset=45., max_drift=.04, step=.02):
    if not 0 < max_offset <= 60 or not 0 <= max_drift <= .08:
        raise ValueError('Alignment search bounds are invalid.')
    ref_by=defaultdict(list); pred_by=defaultdict(list)
    for note in reference:
        if note['pitch'] % 2 == 0: ref_by[note['pitch']].append(note['start'])
    for note in predicted:
        if note['pitch'] % 2 == 0: pred_by[note['pitch']].append(note['start'])
    total=sum(map(len,ref_by.values()))
    if total < 12 or sum(map(len,pred_by.values())) < 12:
        raise ValueError('Too few calibration attacks; supply explicit alignment anchors.')
    pairs=[(np.asarray(sorted(times)),np.asarray(sorted(pred_by[p]))) for p,times in ref_by.items() if pred_by[p]]
    if not pairs: raise ValueError('No common calibration pitches.')
    # Bound complexity on dense or long transcriptions; preserve time coverage.
    samples=[]
    for ref,actual in pairs:
        stride=max(1,math.ceil(total/1000))
        samples.append((ref[::stride],actual))
    h=round(max_offset/step)
    def histogram(s):
        hist=np.zeros(h*2+1)
        for ref,actual in samples:
            # Batch per pitch to avoid allocating a full histogram for each
            # attack while bounding peak memory on long, repeated passages.
            for start in range(0,len(ref),32):
                diffs=actual[None,:]-ref[start:start+32,None]*s
                valid=diffs[np.abs(diffs)<=max_offset]
                bins=np.rint(valid/step).astype(int)+h
                hist+=np.bincount(np.clip(bins,0,2*h),minlength=2*h+1)
        return np.convolve(hist,[.25,.5,1,1,1,.5,.25],mode='same')
    def nearest(s,o):
        count=0; quality=0.
        for ref,actual in pairs:
            q=ref*s+o;i=np.searchsorted(actual,q)
            delta=np.minimum(np.abs(actual[np.minimum(i,len(actual)-1)]-q),np.abs(actual[np.maximum(i-1,0)]-q))
            count+=int(np.sum(delta<=.05))
            quality+=float(np.maximum(0.,1.-delta/.05).sum())
        return count,quality
    coarse=[]
    for s in np.linspace(1-max_drift,1+max_drift,41 if max_drift else 1):
        hist=histogram(s);chosen=[]
        for i in np.argsort(hist)[::-1]:
            if all(abs(i-j)>10 for j in chosen):
                chosen.append(i);o=(i-h)*step;coarse.append((nearest(float(s),o),float(s),o))
            if len(chosen)==2:break
    _,s0,o0=max(coarse,key=lambda q:(q[0],-abs(q[1]-1),-abs(q[2])))
    ds=max_drift/20 if max_drift else 0
    scales=np.unique(np.clip(np.linspace(s0-ds,s0+ds,21),1-max_drift,1+max_drift))
    offsets=np.unique(np.clip(np.linspace(o0-.12,o0+.12,25),-max_offset,max_offset))
    count,scale,offset=max(((nearest(float(s),float(o)),float(s),float(o)) for s in scales for o in offsets),
                            key=lambda q:(q[0],-abs(q[1]-1),-abs(q[2])))
    end=max(n['start'] for n in reference)
    confidence=count[0]/max(1,total)
    if confidence < .10:
        raise ValueError('Weak global alignment; check that score and recording are the same version.')
    return {'anchors':[(0.,offset),(end,offset+(scale-1)*end)],'scale':scale,'offset_seconds':offset,
            'calibration_pitch_classes':'even','calibration_nearest_fraction':confidence,
            'warning':'Estimated global timing only. Use the same frozen anchors for all variants; different arrangements are not corrected.'}
