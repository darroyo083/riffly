"""Local ensemble. Run the transformer after the Dettato CUDA process exits."""
import json
from io import BytesIO
from pathlib import Path
import sys

from .providers import pitch_range
from .tabcnn import add_position_evidence, match_attacks


def combine(current, candidate, evidence):
    if not candidate or len(candidate) < .7 * len(current):
        return current
    # Match attacks one-to-one, using the same tolerance as the benchmark.
    matched = {i for i, _ in match_attacks(current, candidate)}
    corroborated = {i for i, _ in match_attacks(current, evidence)}
    extras = [n for i, n in enumerate(current) if i in corroborated and i not in matched]
    return sorted(candidate + extras, key=lambda n: n["start"])


def consensus_indices(notes, *sources):
    return {i for source in sources for i, _ in match_attacks(notes, source)}


def apply_consensus(data, extra=None):
    original = data["notes"]
    keep = set(data.pop("supported"))
    if extra:
        keep.update(consensus_indices(original, extra))
    evidence = data.pop("tab")
    filtered = [{k: v for k, v in n.items() if k != "position_hint"}
                for i, n in enumerate(original) if i in keep]
    if filtered and len(filtered) < len(original):
        data["original_notes"] = original
        data["notes"] = add_position_evidence(filtered, evidence)


def run(audio, path, duration, review=""):
    import librosa
    import torch
    import pretty_midi
    from mt3_infer import MT3Session

    torch.set_num_threads(2)
    session = MT3Session(model="yourmt3", device="cuda", auto_download=False)
    session.load()
    samples, rate = librosa.load(audio, sr=16000, mono=True)
    buffer = BytesIO()
    session.infer(samples, sr=rate).save(file=buffer)
    buffer.seek(0)
    midi = pretty_midi.PrettyMIDI(buffer)
    candidate = [{"pitch": n.pitch, "start": n.start, "end": min(duration, n.end)}
                 for track in midi.instruments if not track.is_drum and 24 <= track.program <= 31
                 for n in track.notes if n.pitch in pitch_range("guitar") and 0 <= n.start < min(duration, n.end)]
    data = json.loads(path.read_text())
    evidence = data.pop("tab")
    for note in data["notes"]:
        note.pop("position_hint", None)
    baseline = data["notes"]
    notes = combine(data["notes"], candidate, evidence)
    if len(notes) > 18000:
        raise ValueError("Too many notes")
    data["notes"] = add_position_evidence(notes, evidence)
    if review:
        data["supported"] = sorted(consensus_indices(notes, baseline, evidence))
        data["tab"] = evidence
        if review == "strict":
            apply_consensus(data)
    path.write_text(json.dumps(data))


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]), float(sys.argv[3]), *sys.argv[4:])
