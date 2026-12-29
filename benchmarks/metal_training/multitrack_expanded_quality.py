"""Quality audit of real local isolation versus synthetic leakage.
Computes only aggregate quality; never changes the reference or outputs audio.
"""
from pathlib import Path
import json,math
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly
from pitchnet import WORK,SR
D=WORK/'expanded-pairs-v2'
def wave(p):
    x,sr=sf.read(p,dtype='float32',always_2d=True);x=x.mean(1)
    if sr!=SR:
        g=math.gcd(sr,SR);x=resample_poly(x,SR//g,sr//g)
    return x
def sisdr(ref,est):
    n=min(len(ref),len(est));a=ref[:n].astype(np.float64);b=est[:n].astype(np.float64)
    a-=a.mean();b-=b.mean();s=a*np.dot(a,b)/max(1e-12,np.dot(a,a));e=b-s
    return 10*np.log10(max(1e-12,np.dot(s,s))/max(1e-12,np.dot(e,e)))
def main():
    m=json.loads((D/'manifest.json').read_text());selection=json.loads((D/'isolation-selection.json').read_text());result={}
    for split,ix in selection.items():
        z=[]
        for i in ix:
            r=m['splits'][split][i];p=D/r['path'];ref=wave(p/'target.wav')
            z.append(dict(index=i,kind=r['kind'],condition=r['condition'],mix=sisdr(ref,wave(p/'mix.wav')),observed=sisdr(ref,wave(p/'observed.wav')),isolated=sisdr(ref,wave(p/'isolated/guitar.wav'))))
        result[split]=z
        print(split,{k:round(float(np.median([r[k] for r in z])),2) for k in ('mix','observed','isolated')},flush=True)
    (D/'isolation-quality.json').write_text(json.dumps(result,indent=2))
if __name__=='__main__':main()
