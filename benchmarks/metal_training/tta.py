"""Pitch-transposition test-time ensemble, entirely offline.

Each view resamples the same authorized input then restores its time/pitch
coordinates. Validation selects the view combination; held-out data never
selects a policy. Non-overlapping evaluation crops are not synthesized.
"""
import argparse,json,math,time
from pathlib import Path
from fractions import Fraction
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly
import torch
from dettato.transcriber import Transcriber
from transfer import Adapter,infer
from pitchnet import WORK,DATA,SR,STEP,LOW,HIGH,read

SHIFTS=(-5,-2,2,5)

def restore(prob,ratio,shift,frames):
    out=np.zeros((2,frames,HIGH-LOW+1),np.float32)
    old=np.arange(prob.shape[1])*STEP
    new=np.arange(frames)*STEP/ratio
    for p in range(HIGH-LOW+1):
        q=p+shift
        if 0<=q<prob.shape[2]:
            for c in range(2):
                out[c,:,p]=np.interp(new,old,prob[c,:,q],left=0,right=0)
    return out

def view(engine,head,x,shift,device):
    ratio=Fraction(2**(shift/12)).limit_denominator(512)
    y=resample_poly(x,ratio.denominator,ratio.numerator).astype(np.float32)
    prob=infer(engine,head,y,device)
    return restore(prob,float(ratio),shift,max(1,math.ceil(len(x)/SR/STEP)))

def input_clip(p):
    x,sr=sf.read(p,dtype='float32',always_2d=True);x=x.mean(1)
    if sr!=SR:
        q=Fraction(SR,sr);x=resample_poly(x,q.numerator,q.denominator).astype(np.float32)
    return x

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--split',choices=['train','validation','test','metal'],default='validation')
    ap.add_argument('--shifts',type=int,nargs='+',default=list(SHIFTS))
    cfg=ap.parse_args();torch.set_num_threads(3);device=torch.device('cuda')
    manifest=json.loads((WORK/'manifest.json').read_text())
    folder=WORK/'tta';folder.mkdir(exist_ok=True)
    engine=Transcriber.from_pretrained('cuda')
    head=Adapter(engine.channels).to(device)
    head.load_state_dict(torch.load(WORK/'transfer-head.pt',weights_only=True,map_location=device));head.eval()
    if cfg.split=='metal':
        cases=[(p.name.removesuffix('.stem.wav'),p) for p in sorted((DATA/'multi-metal').glob('*.stem.wav'))]
    else:
        cases=[(f'{cfg.split}-{i:03d}-base',r) for i,r in enumerate(manifest[cfg.split])]
    started=time.monotonic()
    for i,(tag,row) in enumerate(cases):
        x=input_clip(row) if cfg.split=='metal' else read(row)[0]
        for s in cfg.shifts:
            path=folder/f'{tag}-s{s:+d}.npy'
            if path.exists():continue
            p=view(engine,head,x,s,device) if s else infer(engine,head,x,device)
            np.save(path,p.astype(np.float16))
        if (i+1)%5==0 or cfg.split=='metal':print('TTA',cfg.split,i+1,'/',len(cases),round(time.monotonic()-started,1),flush=True)

if __name__=='__main__':main()
