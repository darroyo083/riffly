"""Find persistent stereo directions without assigning musical roles."""
from contextlib import ExitStack


def directions(audio):
    import numpy as np
    from scipy.ndimage import gaussian_filter1d
    from scipy.signal import find_peaks, stft

    left, right = stft(audio.T, nperseg=2048, noverlap=1536)[2]
    ratio = (right-left)/(right+left+1e-12)
    valid = (abs(ratio.imag) < .06) & (abs(ratio.real) <= 1.01)
    hist = np.histogram(ratio.real[valid], bins=205, range=(-1.025, 1.025),
                        weights=abs(left+right)[valid])[0]
    density = gaussian_filter1d(hist, 1.5)
    peaks = find_peaks(density, distance=15, prominence=.10*density.max())[0]
    return (peaks-102)/100


def split(path):
    import numpy as np
    import soundfile as sf

    with sf.SoundFile(path) as source:
        if source.channels != 2:
            return []
        size = source.samplerate*10
        votes = []
        active = 0
        for block in source.blocks(blocksize=size, dtype="float32"):
            if len(block) < 2048 or np.std(block) < 1e-5:
                continue
            active += 1
            pans = directions(block)
            if len(pans) == 2 and pans[1]-pans[0] >= .20:
                votes.append(pans)
        if not votes:
            return []
        center = np.median(votes, axis=0)
        stable = np.max(abs(np.array(votes)-center), axis=1) <= .075
        if stable.sum() < .6*active:
            return []
        inverse = np.linalg.inv(np.stack([1-center, 1+center]))
        paths = [path.with_name(f"part{i}.wav") for i in range(2)]
        source.seek(0)
        with ExitStack() as stack:
            outputs = [stack.enter_context(sf.SoundFile(p, "w", source.samplerate, 1, subtype="FLOAT"))
                       for p in paths]
            for block in source.blocks(blocksize=size, dtype="float32"):
                for out, channel in zip(outputs, inverse @ block.T):
                    out.write(channel)
        return paths
