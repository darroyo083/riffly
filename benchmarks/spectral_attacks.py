"""Check note attacks against pitch-specific spectral flux."""

from collections import defaultdict

import numpy as np
import soundfile as sf

from backend.riffly.music import Detection


def refine_attacks(path, events: list[Detection]) -> list[Detection]:
    if not events:
        return events
    audio, rate = sf.read(path, dtype="float32", always_2d=True)
    hop = max(1, round(rate * 0.005))
    width = max(hop * 4, round(rate * 0.024))
    fft_size = 1 << (width * 3 - 1).bit_length()
    pitches = sorted(set(note.pitch for note in events))
    frequencies = 440 * 2 ** ((np.asarray(pitches) - 69) / 12)
    harmonics = frequencies[:, None] * np.arange(1, 5)
    bins = np.minimum(np.rint(harmonics * fft_size / rate).astype(int), fft_size // 2)
    search_radius = 6
    mono = audio.mean(axis=1)
    frames = np.lib.stride_tricks.sliding_window_view(np.pad(mono, (width // 2, width // 2)), width)[::hop]
    envelope = np.empty((len(frames), len(pitches)), dtype=np.float32)
    window = np.hanning(width).astype(np.float32)
    for offset in range(0, len(frames), 256):
        block = frames[offset:offset + 256]
        spectrum = np.abs(np.fft.rfft(block * window, fft_size))
        energy = np.log1p(spectrum[:, bins])
        envelope[offset:offset + len(block)] = np.average(energy, axis=2, weights=[4, 3, 2, 1])
    flux = np.maximum(0, envelope[2:] - envelope[:-2])
    flux = np.pad(flux, ((1, 1), (0, 0)))
    indices = {pitch: index for index, pitch in enumerate(pitches)}
    groups = defaultdict(list)
    for index, event in enumerate(events):
        groups[event.pitch].append((event.start, index))
    refined = events.copy()
    for pitch, group in groups.items():
        ordered = sorted(group)
        series = flux[:, indices[pitch]]
        for order, (start, index) in enumerate(ordered):
            event = events[index]
            center = round(start * rate / hop)
            low, high = max(1, center - search_radius), min(len(series) - 1, center + search_radius + 1)
            candidates = [i for i in range(low, high) if series[i] >= max(series[i - 1], series[i + 1])]
            if not candidates:
                continue
            peak = max(candidates, key=lambda i: series[i] / (1 + 0.15 * abs(i - center)))
            baseline = float(np.median(series[max(0, center - 12):center + 13]))
            if series[peak] < max(0.10, 2.5 * baseline):
                continue
            time = peak * hop / rate
            if order and time - ordered[order - 1][0] <= 0.015:
                continue
            if order + 1 < len(ordered) and ordered[order + 1][0] - time <= 0.015:
                continue
            if event.end - time > 0.015:
                refined[index] = event.model_copy(update={"start": time})
    return refined
