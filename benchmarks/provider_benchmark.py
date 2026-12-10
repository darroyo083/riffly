"""Reproducible, zero-vendor-spend separation/transcription benchmark.

Only --transcriber muscriptor sends audio to an online service. Generated
fixtures contain no third-party content. --guitarset adds credited CC BY-NC audio,
which stays local when using Basic Pitch.
"""
from __future__ import annotations

import argparse
from contextlib import redirect_stdout
import json
import math
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import soundfile as sf

from benchmarks.fixtures import RATE, create_fixtures
from backend.riffly.fingering import finger_notes
from backend.riffly.music import Detection, default_fingering


def db_ratio(numerator: float, denominator: float) -> float | None:
    if numerator <= 0:
        return None
    return 10 * math.log10(numerator / max(denominator, 1e-24))


def separation_metrics(reference, estimated):
    if reference.shape != estimated.shape or not np.isfinite(estimated).all():
        raise ValueError(f"Incompatible reference / estimate shapes: {reference.shape}, {estimated.shape}")
    ref, est = (np.asarray(x, dtype=np.float64).ravel() for x in (reference, estimated))
    def energy(x): return float(np.dot(x, x))
    sdr = db_ratio(energy(ref), energy(ref - est))
    ref, est = ref - ref.mean(), est - est.mean()
    scale = float(np.dot(ref, est)) / max(energy(ref), 1e-24)
    target = scale * ref
    return {"sdr_db": sdr, "si_sdr_db": db_ratio(energy(target), energy(est - target))}


def overlap_add(audio, infer, rate, core_seconds, overlap_seconds):
    """Overlap *waveforms*, then call the transcriber once on reconstructed audio.

    Context windows overlap, preserve sample indices, and blend only across that
    overlap. Applying a single transcriber and fingering pass avoids duplicate
    boundary notes; it cannot guarantee model consistency across boundaries.
    """
    core, context = round(core_seconds * rate), round(overlap_seconds * rate)
    if core < 1 or context < 0 or context * 2 >= core:
        raise ValueError("Require positive core and 0 <= overlap < core/2")
    output = np.zeros_like(audio, dtype=np.float64)
    weights = np.zeros(len(audio), dtype=np.float64)
    for begin in range(0, len(audio), core):
        end = min(begin + core, len(audio))
        lo, hi = max(0, begin - context), min(len(audio), end + context)
        separated = infer(audio[lo:hi])
        if separated.shape != audio[lo:hi].shape or not np.isfinite(separated).all():
            raise ValueError("Separator returned misaligned or nonfinite audio")
        w = np.ones(hi - lo)
        if begin and context:
            bound = min(hi, begin + context)
            w[:bound - lo] = (np.arange(lo, bound) - (begin - context) + 0.5) / (2 * context)
        if end < len(audio) and context:
            lo_fade = max(lo, end - context)
            w[lo_fade - lo:] = ((end + context) - np.arange(lo_fade, hi) - 0.5) / (2 * context)
        output[lo:hi] += separated * w[:, None]
        weights[lo:hi] += w
    return (output / np.maximum(weights[:, None], 1e-12)).astype(np.float32)


def timed_pairs(reference, estimated, fields, tolerance=.05):
    """One-to-one maximum-cardinality onset matches per exact-key group."""
    def grouped(notes):
        result = {}
        for index, note in enumerate(notes):
            result.setdefault(tuple(note[name] for name in fields), []).append((note["start"], index))
        return result

    ref, est = grouped(reference), grouped(estimated)
    pairs = []
    for key in ref.keys() & est.keys():
        a, b = sorted(ref[key]), sorted(est[key])
        i = j = 0
        while i < len(a) and j < len(b):
            diff = a[i][0] - b[j][0]
            if abs(diff) <= tolerance:
                pairs.append((a[i][1], b[j][1]))
                i, j = i + 1, j + 1
            elif diff < 0:
                i += 1
            else:
                j += 1
    return pairs


def note_metrics(reference, events, track, bpm=None, reference_bpm=None):
    raw = [event.model_dump() for event in events]
    notes = finger_notes(events, default_fingering(track)).notes
    est = [note.model_dump() for note in notes]
    note_pairs = timed_pairs(reference, raw, ("pitch",))
    # Fingering output pitch is reconstructed from the tuning to avoid assuming
    # the score format holds MIDI pitch in addition to the displayed position.
    tuning = default_fingering(track).tuning
    for note in est:
        note["pitch"] = tuning[note["string"] - 1] + note["fret"]
    tab_pairs = timed_pairs(reference, est, ("pitch", "string", "fret"))
    placed_pitch_pairs = timed_pairs(reference, est, ("pitch",))
    matched = {i for i, _ in note_pairs}
    chords = []
    for i, item in sorted(enumerate(reference), key=lambda x: x[1]["start"]):
        if not chords or item["start"] - reference[chords[-1][0]]["start"] > .05:
            chords.append([])
        chords[-1].append(i)
    chords = [indices for indices in chords if len(set(reference[i]["pitch"] for i in indices)) >= 3]
    bends = sum(n.get("bend", 0) > 0 for n in reference)
    duration_errors = [abs((reference[i]["end"] - reference[i]["start"]) -
                           (raw[j]["end"] - raw[j]["start"])) for i, j in note_pairs]
    def f1(n, d): return 2 * n / d if d else None
    return {
        "note_f1": f1(len(note_pairs), len(reference) + len(raw)),
        "tab_f1": f1(len(tab_pairs), len(reference) + len(est)),
        "fingering_accuracy_on_placed_pitch_matches": len(tab_pairs) / len(placed_pitch_pairs)
        if placed_pitch_pairs else None,
        "reference_notes": len(reference), "estimated_notes": len(raw), "placed_notes": len(est),
        "missed_notes": len(reference) - len(note_pairs),
        "extra_notes": len(raw) - len(note_pairs),
        "reference_chords": len(chords), "missed_chords": sum(not (set(c) <= matched) for c in chords),
        "reference_bends": bends, "matched_bends": sum(
            reference[i].get("bend", 0) > 0 and reference[i].get("bend") == raw[j].get("bend")
            for i, j in note_pairs
        ) if bends else None,
        "matched_duration_mae_ms": 1000 * statistics.mean(duration_errors) if duration_errors else None,
        "detected_bpm": bpm, "reference_bpm": reference_bpm,
    }


def samples(folder, guitarset):
    fixture_folder = folder / "fixtures"
    manifest = create_fixtures(fixture_folder)
    def read(name): return sf.read(fixture_folder / f"{name}.wav", dtype="float32", always_2d=True)[0]
    chord, solo, bass = read("chords"), read("solo"), read("bass")
    backing = read("mix") - .7 * chord - .8 * bass
    # End a sustained chord just beyond the 4-second reference chunk boundary.
    cases = {
        "distorted_lead+rhythm+bass+drums": (.95 * solo, .65 * chord + .8 * bass + backing, manifest["solo"]),
        "clean_chords+bass+drums": (.7 * chord, .8 * bass + backing, manifest["chords"]),
        "bass+two_guitars+drums": (.8 * bass, .65 * chord + .8 * solo + backing, manifest["bass"]),
    }
    if guitarset:
        for i, case in enumerate(json.loads((guitarset / "reference.json").read_text()).items()):
            name, metadata = case
            audio, rate = sf.read(guitarset / f"{name}.wav", dtype="float32", always_2d=True)
            if rate != RATE or audio.shape[1] not in {1, 2}:
                raise ValueError("GuitarSet extraction must provide 44.1 kHz mono/stereo")
            audio = audio[:, :1] if audio.shape[1] == 1 else audio
            stereo = np.repeat(audio, 2, axis=1) if audio.shape[1] == 1 else audio
            stereo *= .25 / max(.05, float(np.max(np.abs(stereo))))
            interference = np.resize(.7 * bass + .5 * solo + .75 * backing, (len(stereo), 2))
            cases[f"acoustic_guitarset_{i}+electric+bass+drums"] = (stereo, interference, metadata)
    for name, (reference, interference, metadata) in cases.items():
        factor = .95 / max(.95, float(np.max(np.abs(reference + interference))))
        reference, interference = reference * factor, interference * factor
        yield name, reference, reference + interference, metadata


class DemucsLocal:
    def __init__(self):
        import torch
        from demucs.pretrained import get_model
        self.torch = torch
        threads = int(os.getenv("RIFFLY_BENCH_THREADS", "4"))
        torch.set_num_threads(threads)
        torch.manual_seed(7)
        self.model = get_model("htdemucs_6s").eval().to("cpu")
        if self.model.samplerate != RATE:
            raise ValueError("Unexpected Demucs sample rate")

    def __call__(self, audio, track):
        from demucs.apply import apply_model
        tensor = self.torch.from_numpy(np.ascontiguousarray(audio.T, dtype=np.float32))
        mean, sigma = tensor.mean(), tensor.std().clamp(min=1e-6)
        with self.torch.inference_mode():
            output = apply_model(self.model, ((tensor - mean) / sigma)[None], device="cpu",
                                 shifts=0, split=True, progress=False, num_workers=0)[0]
        stem = self.model.sources.index("bass" if track == "bass" else "guitar")
        return (output[stem] * sigma + mean).numpy().T


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--guitarset", type=Path)
    parser.add_argument("--transcriber", choices=("basic-pitch", "muscriptor"), default="basic-pitch")
    parser.add_argument("--separator", choices=("none", "demucs"), default="demucs")
    parser.add_argument("--core", type=float, default=4)
    parser.add_argument("--context", type=float, default=.65)
    parser.add_argument("--minutes", type=float, nargs="*", default=[])
    parser.add_argument("--case", action="append", default=[])
    parser.add_argument("--mode", action="append", choices=(
        "original", "isolated_reference", "demucs_whole_request", "demucs_outer_chunks"), default=[])
    parser.add_argument("--skip-excerpt", action="store_true")
    args = parser.parse_args()
    if args.transcriber == "muscriptor" and args.guitarset:
        parser.error("Use generated fixtures only with online MuScriptor")
    if args.transcriber == "basic-pitch":
        from basic_pitch import ICASSP_2022_MODEL_PATH
        from basic_pitch.inference import Model, predict
        model = Model(ICASSP_2022_MODEL_PATH)
    else:
        from backend.riffly.providers import DEFAULT_MUSCRIPTOR, MuScriptor
        transcriber = MuScriptor(DEFAULT_MUSCRIPTOR)
    separator = None
    if args.separator != "none":
        started = time.monotonic()
        try:
            separator = DemucsLocal()
            print(json.dumps({"step": "load_separator", "elapsed_sec": time.monotonic() - started}), flush=True)
        except Exception as exc:
            print(json.dumps({"step": "load_separator", "error": f"{type(exc).__name__}: {exc}"}), flush=True)

    def evaluate(folder, name, reference, audio, case, length=None):
        track = case["track"]
        labels = case["notes"]
        if length:
            samples_needed = round(length * 60 * RATE)
            if samples_needed <= len(audio):
                raise ValueError("--minutes must exceed excerpt duration")
            period = len(audio) / RATE
            labels = [dict(n, start=n["start"] + j * period, end=min(length * 60, n["end"] + j * period))
                      for j in range(math.ceil(samples_needed / len(audio)))
                      for n in labels if n["start"] + j * period < length * 60]
            reference = np.resize(reference, (samples_needed, 2))
            audio = np.resize(audio, (samples_needed, 2))
        methods = ["original", "isolated_reference"]
        if separator:
            methods.extend(("demucs_whole_request", "demucs_outer_chunks"))
        for mode in methods:
            if args.mode and mode not in args.mode:
                continue
            row = {"case": name, "track_id": case.get("track_id"), "mode": mode,
                   "duration_sec": len(audio) / RATE, "transcriber": args.transcriber,
                   "cost_usd_vendor": 0}
            started = time.monotonic()
            try:
                if mode == "demucs_whole_request":
                    target = separator(audio, track)
                elif mode == "demucs_outer_chunks":
                    target = overlap_add(audio, lambda chunk: separator(chunk, track), RATE, args.core, args.context)
                else:
                    target = audio if mode == "original" else reference
                infer_done = time.monotonic()
                if mode != "isolated_reference":
                    row.update(separation_metrics(reference, target))
                path = folder / "input.wav"
                sf.write(path, target, RATE)
                t0 = time.monotonic()
                if args.transcriber == "basic-pitch":
                    with redirect_stdout(sys.stderr):
                        _, _, note_events = predict(str(path), model, minimum_note_length=44,
                                                    minimum_frequency=30, maximum_frequency=1500)
                    events = [Detection(start=float(start), end=float(min(end, len(audio) / RATE)),
                                        pitch=int(pitch), confidence=float(amp), bend=0)
                              for start, end, pitch, amp, _ in note_events
                              if float(start) < len(audio) / RATE and min(end, len(audio) / RATE) - start > .025]
                    bpm = None
                else:
                    result = transcriber.transcribe(path, track, len(audio) / RATE)
                    events, bpm = result.notes, result.bpm
                t1 = time.monotonic()
                row.update(note_metrics(labels, events, track, bpm, case.get("reference_bpm")))
                row.update(separation_sec=infer_done - started, transcription_sec=t1 - t0)
            except Exception as exc:
                row["error"] = f"{type(exc).__name__}: {exc}"
            row["elapsed_sec"] = time.monotonic() - started
            print(json.dumps(row, ensure_ascii=False, allow_nan=False), flush=True)

    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        for name, reference, audio, case in samples(folder, args.guitarset):
            if args.case and not any(pattern in name for pattern in args.case):
                continue
            if not args.skip_excerpt:
                evaluate(folder, name, reference, audio, case)
            for duration in args.minutes:
                evaluate(folder, name, reference, audio, case, duration)


if __name__ == "__main__":
    main()
