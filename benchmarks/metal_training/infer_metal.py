"""Inference on reserved user-provided recordings; no training or calibration."""
import json,sys
from pathlib import Path
import numpy as np,soundfile as sf,torch
from scipy.signal import resample_poly
from fractions import Fraction
from pitchnet import PitchNet,features,predict,decode,SR
WORK=Path('/work');DATA=Path('/data/multi-metal')
def main():
 device=torch.device('cuda');torch.set_num_threads(3);model=PitchNet().to(device);model.load_state_dict(torch.load(WORK/'best-pitchnet.pt',weights_only=True,map_location=device));model.eval();frozen=json.loads((WORK/'frozen.json').read_text());result={}
 for path in sorted(DATA.glob('*.stem.wav')):
  x,sr=sf.read(path,dtype='float32',always_2d=True);x=x.mean(1)
  if sr!=SR:
   q=Fraction(SR,sr);x=resample_poly(x,q.numerator,q.denominator).astype(np.float32)
  duration=len(x)/SR;f=features(x,device);prob=predict(model,f,device);notes=decode(prob,duration,frozen['threshold'],frozen['active']);name=path.name.removesuffix('.stem.wav');np.save(WORK/(name+'-prob.npy'),prob.astype(np.float16));result[name]=notes;print(name,'predicted',len(notes),flush=True)
 (WORK/'metal-predictions.json').write_text(json.dumps(result),encoding='utf-8')
if __name__=='__main__':main()
