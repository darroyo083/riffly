"""Deterministic stereo-consensus tests; no copyrighted media or model weights."""
import numpy as np
import pytest
import soundfile as sf
from backend.riffly import spatial


def need_scipy():
    pytest.importorskip('scipy.signal',exc_type=ImportError)
    pytest.importorskip('scipy.ndimage',exc_type=ImportError)


def test_robust_pair_two_peaks_and_third_guard():
    need_scipy();h=np.zeros((7,201));h[:,45]=.61;h[:,155]=.39
    assert np.allclose(spatial.robust_pair(h),[-.55,.55],atol=.02)
    h2=np.zeros((7,201));h2[:,45]=.45;h2[:,100]=.38;h2[:,155]=.17
    assert spatial.robust_pair(h2) is None
    mono=np.zeros((7,201));mono[:,100]=1
    assert spatial.robust_pair(mono) is None


def test_short_block_fallback_recovers_fixed_panning(tmp_path,monkeypatch):
    need_scipy();sr=22050;t=np.arange(8*sr)/sr
    # Original non-musical tone exercise: independently changing harmonics.
    a=(np.sin(2*np.pi*147*t)+.22*np.sin(2*np.pi*294*t))*(.65+.25*np.sin(2*np.pi*.7*t))*.15
    b=(np.sin(2*np.pi*233*t)+.25*np.sin(2*np.pi*466*t))*(.65+.25*np.cos(2*np.pi*.9*t))*.13
    x=np.stack([1.5*a+.55*b,.5*a+1.45*b],axis=1).astype(np.float32)
    path=tmp_path/'mix.wav';sf.write(path,x,sr,subtype='FLOAT')
    monkeypatch.setattr(spatial,'directions',lambda audio:np.array([]))
    parts=spatial.split(path);assert len(parts)==2
    y=[sf.read(p)[0] for p in parts]
    assert np.corrcoef(y[0],a)[0,1]>.95 and np.corrcoef(y[1],b)[0,1]>.95
    mono=tmp_path/'mono.wav';sf.write(mono,np.stack([a+b,a+b],axis=1),sr,subtype='FLOAT')
    assert spatial.split(mono)==[]
