"""Oracle enrolment experiment. Learn spectral templates outside the test interval."""
import numpy as np
from scipy.signal import stft, istft
from sklearn.decomposition import NMF
import soundfile as sf
from benchmarks.players import ROOT, OUT, RATE, load_audio
from benchmarks.isolation_quality import si_sdr


def spectrum(audio):
    return stft(audio, nperseg=4096, noverlap=3584)[2]


def templates(path):
    examples = load_audio(path, start=19, seconds=17).mean(axis=1)
    model = NMF(n_components=24, random_state=17, init="random", max_iter=150)
    model.fit(abs(spectrum(examples)[:600]).T)
    return model.components_.T


def run(folder):
    bases = [templates(folder/f"guitar{i}.wav") for i in (1,2)]
    dictionary = np.hstack(bases)
    dictionary /= np.linalg.norm(dictionary,axis=0)+1e-10
    mixture = load_audio(folder/"mix.wav", start=8, seconds=10).mean(axis=1)
    spec = spectrum(mixture)
    target = abs(spec[:600])
    projection = dictionary.T @ target
    gram = dictionary.T @ dictionary
    activation = np.ones_like(projection)
    for _ in range(80):
        activation *= projection / (gram @ activation + 1e-10)
    power = np.stack([(dictionary[:,part] @ activation[part])**2 for part in (slice(24),slice(24,None))])
    weights = power / (power.sum(axis=0)+1e-15)
    for i, mask in enumerate(weights):
        estimate = istft(spec[:600]*mask, nperseg=4096, noverlap=3584, nfft=4096)[1][:len(mixture)]
        truth = load_audio(folder/f"guitar{i+1}.wav", start=8, seconds=10).mean(axis=1)
        print(folder.name,i,si_sdr(truth,mixture),si_sdr(truth,estimate),flush=True)
        sf.write(OUT/f"enrolled-{folder.name}-{i}.wav",estimate,RATE)


if __name__ == "__main__":
    for name in ("demo2","demo3","demo5"):
        run(ROOT/name)
