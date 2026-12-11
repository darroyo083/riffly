"""Score isolation against an aligned guitar recording, with optional remote note F1."""

import argparse
import json
from pathlib import Path

import numpy as np

from backend.riffly.isolation_engine import load_audio
from backend.riffly.providers import DEFAULT_MUSCRIPTOR, MuScriptor, ProviderError
from benchmarks.fingering_compare import match


def si_sdr(reference, estimate):
    reference = reference.astype(np.float64).ravel()
    estimate = estimate.astype(np.float64).ravel()
    reference -= reference.mean()
    estimate -= estimate.mean()
    target = np.dot(estimate, reference) / np.dot(reference, reference) * reference
    error = estimate - target
    return 10 * np.log10(np.dot(target, target) / np.dot(error, error))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidates", nargs="+", type=Path)
    parser.add_argument("--note-reference", type=Path)
    args = parser.parse_args()
    reference = load_audio(args.reference)
    annotations = json.loads(args.note_reference.read_text(encoding="utf-8"))["notes"] if args.note_reference else None
    transcriber = MuScriptor(DEFAULT_MUSCRIPTOR)
    for path in args.candidates:
        candidate = load_audio(path)
        if candidate.shape != reference.shape:
            raise ValueError(f"La pista {path} debe estar alineada con la referencia.")
        report = {"file": str(path), "si_sdr_db": round(si_sdr(reference, candidate), 3)}
        if annotations is not None:
            try:
                result = transcriber.transcribe(path, "guitar", len(reference) / 44100)
                events = [note.model_dump() for note in result.notes]
                matched = len(match(annotations, events))
                report |= {"reference_notes": len(annotations), "detected_notes": len(events), "matched": matched,
                           "f1": round(2 * matched / (len(annotations) + len(events)), 4)}
            except ProviderError as error:
                report["transcriber_error"] = str(error)
        print(json.dumps(report), flush=True)


if __name__ == "__main__":
    main()
