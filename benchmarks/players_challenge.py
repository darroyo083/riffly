"""Challenge the stereo estimator with real duets and parallel harmonies."""
from benchmarks.players import ROOT, OUT, RATE, SECONDS, load_audio, spatial, sf, np, load, json


def challenges():
    import librosa

    source = ROOT / "holdout" / "guitarset-293"
    audio = load_audio(source.with_suffix(".wav"), seconds=SECONDS).mean(axis=1)
    audio *= .035/audio.std()
    for interval in (4, 7, 12):
        case = f"parallel{interval}"
        shifted = librosa.effects.pitch_shift(audio, sr=RATE, n_steps=interval)
        tracks = [audio, shifted]
        for i, track in enumerate(tracks):
            ref = load(source.with_suffix(".reference.json"))
            ref["notes"] = [dict(n, pitch=n["pitch"]+i*interval, fret=n["fret"]+i*interval)
                            for n in ref["notes"] if n["start"] < SECONDS]
            (OUT/f"{case}-{i}.json").write_text(json.dumps(ref))
            sf.write(OUT/f"{case}-{i}.wav", track, RATE, subtype="FLOAT")
        stereo = np.array(tracks).T @ np.array([[1.5,.5],[.5,1.5]])
        save(case, stereo)
    for name in ("demo5","demo2","demo3"):
        for i in range(2):
            stem = load_audio(ROOT/name/f"guitar{i+1}.wav", start=8, seconds=SECONDS)
            sf.write(OUT/f"{name}-{i}.wav", stem.mean(axis=1), RATE, subtype="FLOAT")
        save(name, load_audio(ROOT/name/"mix.wav", start=8, seconds=SECONDS))


def save(case, stereo):
    folder = OUT/"inputs"
    sf.write(folder/f"{case}-mix.wav", stereo, RATE, subtype="FLOAT")
    pans, methods = spatial(stereo)
    print(case, pans, flush=True)
    for method, tracks in methods.items():
        for i, track in enumerate(tracks):
            sf.write(folder/f"{case}-{method}-{i}.wav", track, RATE, subtype="FLOAT")


if __name__ == "__main__":
    challenges()
