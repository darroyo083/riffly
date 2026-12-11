import numpy as np
from benchmarks.players import ROOT, spatial,load_audio
from benchmarks.isolation_quality import si_sdr
for name in ("demo2","demo3","demo5"):
    stems=np.array([load_audio(ROOT/name/f"guitar{i}.wav",start=8,seconds=10).mean(axis=1) for i in (1,2)])
    for p,q in ((-.373,.284),(-.137,.113),(-.71,.56)):
        stereo=stems.T @ np.array([[1-p,1+p],[1-q,1+q]])
        pans,methods=spatial(stereo)
        print(name,p,q,pans,{m:np.round([si_sdr(r,x) for r,x in zip(stems,tracks)],1) for m,tracks in methods.items()})
