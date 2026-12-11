from benchmarks.players import OUT, RATE, load_audio, sf
from backend.riffly.isolation_engine import TorchRoformer
from pathlib import Path


def separate():
    model = TorchRoformer(Path("/models/lead-rhythm.ckpt"), "lead-rhythm.yaml", "cuda", 2)
    for source in sorted((OUT/"inputs").glob("*-mix.wav")):
        case = source.stem.removesuffix("-mix")
        if (source.parent/f"{case}-neural-1.wav").exists():
            continue
        path = OUT / "inputs"
        mix = load_audio(path/f"{case}-mix.wav")
        target = path/f"{case}-neural-0.wav"
        with sf.SoundFile(target, "w", RATE, 2, subtype="FLOAT") as output:
            model.separate(mix, {"lead": output}, lambda *_: None)
        sf.write(path/f"{case}-neural-1.wav", mix-load_audio(target), RATE, subtype="FLOAT")
        print(case, flush=True)


if __name__ == "__main__":
    separate()
