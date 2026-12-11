"""Controlled paired guitar recordings. Keep source labels away from separation."""
import json
from pathlib import Path
import numpy as np
import soundfile as sf
from scipy.signal import stft, istft, find_peaks
from scipy.ndimage import gaussian_filter1d
from backend.riffly.isolation_engine import load_audio
from benchmarks.music_precision import load

ROOT = Path(".lab/music-precision")
OUT = ROOT / "players"
RATE = 44100
SECONDS = 10
CASES = {
    "electric": (("guitar-techs-p3-01", "guitar-techs-p3-06"), (-.55, .4)),
    "mixed": (("guitarset-228", "guitar-techs-p3-10"), (-.32, .25)),
    "mono": (("guitarset-280", "guitar-techs-p3-12"), (0, 0)),
    "trio": (("guitarset-350", "P1_chords_Set1_m7", "P2_chords_Set2_dim"), (-.7, 0, .7)),
    "single": (("guitarset-260",), (.2,)),
    "drive": (("guitar-techs-p3-02", "guitar-techs-p3-05"), (-.4, .45)),
    "room": (("guitarset-245", "guitarset-315"), (-.6, .5)),
    "close": (("guitarset-207", "guitar-techs-p3-09"), (-.04, .05)),
}


def spatial(audio):
    # Estimate stable pan directions from locally coherent time-frequency bins.
    spec = stft(audio.T, nperseg=2048, noverlap=1536)[2]
    left, right = spec
    mid = (right + left) / 2
    ratio = (right - left) / (right + left + 1e-12)
    valid = (abs(ratio.imag) < .06) & (abs(ratio.real) <= 1.01)
    hist = np.histogram(ratio.real[valid], bins=205, range=(-1.025, 1.025),
                        weights=abs(mid[valid]))[0]
    density = gaussian_filter1d(hist, 1.5)
    peaks = find_peaks(density, distance=15, prominence=.10*density.max())[0]
    pans = (peaks - 102) / 100
    if len(pans) < 2:
        return pans, {}
    outputs = {}
    if len(pans) == 2:
        mixing = np.stack([1-pans, 1+pans])
        outputs["inverse"] = np.linalg.solve(mixing, audio.T)
    distance = abs(ratio[None] - pans[:, None, None])
    weights = 1 / (.0025 + distance**2)
    masked = mid * weights / weights.sum(axis=0)
    outputs["mask"] = istft(masked, nperseg=2048, noverlap=1536)[1][:, :len(audio)]
    return pans, outputs


def make():
    OUT.mkdir(exist_ok=True)
    inputs = OUT / "inputs"
    inputs.mkdir(exist_ok=True)
    for case, (names, pans) in CASES.items():
        stereo = np.zeros((RATE*SECONDS, 2))
        for index, (name, pan) in enumerate(zip(names, pans)):
            folder = next(f for f in (ROOT/"confirmation", ROOT/"holdout") if (f/f"{name}.wav").exists())
            audio = load_audio(folder/f"{name}.wav", seconds=SECONDS).mean(axis=1)
            if case == "drive" and index == 0:
                audio = np.tanh(3*audio/audio.std())
            audio = audio * (.035/audio.std())
            sf.write(OUT/f"{case}-{index}.wav", audio, RATE, subtype="FLOAT")
            stereo += audio[:,None] * np.array([1-pan, 1+pan])
            ref = load(folder/f"{name}.reference.json")
            ref["notes"] = [note for note in ref["notes"] if note["start"] < SECONDS]
            (OUT/f"{case}-{index}.json").write_text(json.dumps(ref))
        if case == "room":
            stereo[1455:] += .24*stereo[:-1455,::-1].copy()
        stereo *= .85/np.max(abs(stereo))
        sf.write(inputs/f"{case}-mix.wav", stereo, RATE)
        estimated, methods = spatial(stereo)
        print(case, estimated)
        for method, tracks in methods.items():
            for i, track in enumerate(tracks):
                sf.write(inputs/f"{case}-{method}-{i}.wav", track*.8/np.max(abs(track)), RATE)


if __name__ == "__main__":
    make()
