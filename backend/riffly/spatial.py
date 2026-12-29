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


def robust_pair(histograms):
    """Find two narrow, repeated directions in short-block histograms.

    This is a fallback only for the existing long-block consensus. A third
    persistent direction, a rank-one mix, or broad ambiguous peaks must not
    yield two invented guitar parts. Thresholds were calibrated on local
    two-stem mixes with disjoint source groups.
    """
    import numpy as np
    from scipy.ndimage import gaussian_filter1d
    from scipy.signal import find_peaks

    if histograms is None or len(histograms) < 2:
        return None
    centers = np.linspace(-1, 1, 201)
    pooled = histograms.mean(0)
    smooth = gaussian_filter1d(pooled, 1.2)
    peaks = find_peaks(np.pad(smooth, (1, 1)), distance=18,
                       prominence=.045 * smooth.max())[0] - 1
    peaks = peaks[(peaks >= 0) & (peaks < len(centers))]
    if len(peaks) < 2:
        return None
    more = find_peaks(np.pad(smooth, (1, 1)), distance=12,
                      prominence=.015 * smooth.max())[0] - 1
    choices = []
    for i in peaks:
        for j in peaks:
            if j - i < 20:
                continue
            masks = [abs(centers - centers[k]) <= .045 for k in (i, j)]
            mass = np.array([pooled[m].sum() for m in masks])
            support = np.array([histograms[:, m].sum(1) for m in masks])
            joint = (support[0] >= .0375) & (support[1] >= .0375)
            if (mass.min() < .05 or mass.sum() < .35
                    or np.min((support >= .0375).mean(1)) < .30
                    or joint.mean() < .20):
                continue
            if any(k not in (i, j) and min(abs(k-i), abs(k-j)) > 12
                   and smooth[k] > .7 * min(smooth[i], smooth[j]) for k in peaks):
                continue
            # Quieter third directions are still evidence of more than two
            # sources when they have independent, persistent spectral mass.
            third = False
            for k in more:
                if not 0 <= k < len(centers) or min(abs(k-i), abs(k-j)) <= 12:
                    continue
                mask = abs(centers - centers[k]) <= .045
                if pooled[mask].sum() >= .10 and (histograms[:, mask].sum(1) >= .025).mean() >= .60:
                    third = True
                    break
            if third:
                continue
            c = np.array([(centers[m] * pooled[m]).sum() / pooled[m].sum() for m in masks])
            choices.append((mass.sum() * joint.mean(), c))
    return max(choices, key=lambda x: x[0])[1] if choices else None


def short_block_directions(source):
    """Recover persistent panning when a short or quiet part defeats voting."""
    import numpy as np
    from scipy.signal import stft

    source.seek(0)
    histograms = []
    covariance = np.zeros((2, 2), dtype=np.float64)
    bins = np.linspace(-1.005, 1.005, 202)
    for block in source.blocks(blocksize=source.samplerate*2, dtype="float32"):
        if len(block) < 2048 or np.std(block) < 1e-5:
            continue
        covariance += block.T @ block
        left, right = stft(block.T, nperseg=2048, noverlap=1536)[2]
        total = left + right
        magnitude = abs(total)
        ratio = (right-left)/(total+1e-12)
        floor = max(1e-7, float(np.quantile(magnitude, .70)))
        mask = ((abs(ratio.imag) < .075) & (abs(ratio.real) <= 1.005)
                & (magnitude >= floor))
        hist = np.histogram(ratio.real[mask], bins=bins,
                            weights=np.sqrt(magnitude[mask]))[0].astype(float)
        if hist.sum():
            histograms.append(hist / hist.sum())
    eig = np.linalg.eigvalsh(covariance)
    if eig[0] / max(eig[-1], 1e-12) < .004:
        return None
    return robust_pair(np.asarray(histograms))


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
        center = None
        if votes:
            candidate = np.median(votes, axis=0)
            stable = np.max(abs(np.array(votes)-candidate), axis=1) <= .075
            if stable.sum() >= .6*active:
                center = candidate
        if center is None:
            center = short_block_directions(source)
        if center is None:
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
