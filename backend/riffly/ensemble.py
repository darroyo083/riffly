"""Local ensemble. Run the transformer after the Dettato CUDA process exits."""
from bisect import bisect_left
from collections import defaultdict
import json
from io import BytesIO
from pathlib import Path
import sys

from .providers import pitch_range
from .tabcnn import add_position_evidence, match_attacks


def has_coverage(current, candidate):
    return bool(candidate) and len(candidate) >= .7 * len(current)


def combine(current, candidate, evidence):
    if not has_coverage(current, candidate):
        return current
    # Match attacks one-to-one, using the same tolerance as the benchmark.
    matched = {i for i, _ in match_attacks(current, candidate)}
    corroborated = {i for i, _ in match_attacks(current, evidence)}
    extras = [n for i, n in enumerate(current) if i in corroborated and i not in matched]
    return sorted(candidate + extras, key=lambda n: n["start"])


BALANCED_MIN_DURATION = .15


def balanced_combination(current, candidate, evidence):
    """Refine the coverage-gated ensemble; preserve unsupported fast reattacks.

    Never filter the Dettato fallback or guess new pitches. With independent
    attack evidence, average paired onsets and suppress only short unconfirmed
    YourMT3+ notes. Two supported nearby reattacks protect an intermediate one.
    """
    original = combine(current, candidate, evidence)
    if not current or not evidence or not has_coverage(current, candidate):
        return original

    pairs = dict(match_attacks(current, candidate))
    by_candidate = {j: i for i, j in pairs.items()}
    tab_support = {i for i, _ in match_attacks(candidate, evidence)}
    confirmed = set(by_candidate) | tab_support
    starts = defaultdict(list)
    for j in confirmed:
        note = candidate[j]
        starts[note["pitch"]].append(note["start"])
    for group in starts.values():
        group.sort()

    def protected_repeat(note):
        group = starts[note["pitch"]]
        onset = note["start"]
        left = bisect_left(group, onset - .22)
        right = bisect_left(group, onset + .025)
        return (left < len(group) and group[left] <= onset - .025
                and right < len(group) and group[right] <= onset + .22)

    refined = []
    for j, note in enumerate(candidate):
        if (j not in confirmed and note["end"] - note["start"] < BALANCED_MIN_DURATION
                and not protected_repeat(note)):
            continue
        if j in by_candidate:
            onset = (current[by_candidate[j]]["start"] + note["start"]) / 2
            # Keep the original duration endpoint; never create an invalid interval.
            if onset < note["end"]:
                note = {**note, "start": onset}
        refined.append(note)
    corroborated = {i for i, _ in match_attacks(current, evidence)}
    refined.extend(n for i, n in enumerate(current) if i in corroborated and i not in pairs)
    return sorted(refined, key=lambda n: n["start"]) or original


SECTION_SECONDS = 4
SECTION_MIN_NOTES = 4
SECTION_MIN_MATCH = .65


def sectional_combination(current, candidate, evidence):
    """Rescue windows of a globally rejected candidate without weakening the gate.

    Return the unchanged balanced result when global coverage passes. On fallback,
    use four-second onset buckets; assign a matched candidate to its baseline
    bucket so an attack spanning a boundary cannot be counted twice. Require
    sufficient events, count coverage and actual one-to-one attack agreement.
    Only the original baseline is retained outside eligible windows.
    """
    if has_coverage(current, candidate):
        return balanced_combination(current, candidate, evidence), None
    if not current or not candidate or not evidence:
        return current, None
    pairs = {j: i for i, j in match_attacks(current, candidate)}
    buckets = defaultdict(lambda: ([], []))
    for note in current:
        buckets[int(note["start"] // SECTION_SECONDS)][0].append(note)
    for j, note in enumerate(candidate):
        anchor = current[pairs[j]]["start"] if j in pairs else note["start"]
        buckets[int(anchor // SECTION_SECONDS)][1].append(note)
    ordered_evidence = sorted(evidence, key=lambda n: n["start"])
    times = [n["start"] for n in ordered_evidence]
    result = []
    accepted = 0
    for k, (baseline, proposed) in sorted(buckets.items()):
        left = bisect_left(times, k * SECTION_SECONDS - .05)
        right = bisect_left(times, (k + 1) * SECTION_SECONDS + .05)
        local_evidence = ordered_evidence[left:right]
        if (len(baseline) >= SECTION_MIN_NOTES and len(proposed) >= SECTION_MIN_NOTES
                and has_coverage(baseline, proposed) and local_evidence
                and len(list(match_attacks(baseline, proposed))) >= SECTION_MIN_MATCH * len(baseline)):
            result.extend(balanced_combination(baseline, proposed, local_evidence))
            accepted += 1
        else:
            result.extend(baseline)
    return (sorted(result, key=lambda n: n["start"]) if accepted else current), {
        "accepted": accepted, "total": len(buckets), "matched": len(pairs),
    }


def apply_balanced_review(data, baseline, candidate, evidence):
    """Attach independent position hints without losing the reversible original."""
    original = combine(baseline, candidate, evidence)
    refined, sections = sectional_combination(baseline, candidate, evidence)
    if sections is not None:
        data["sections"] = sections
    if refined != original:
        data["original_notes"] = add_position_evidence([dict(n) for n in original], evidence)
    data["notes"] = add_position_evidence([dict(n) for n in refined], evidence)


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
    data["coverage"] = [len(baseline), len(candidate), has_coverage(baseline, candidate)]
    if len(notes) > 18000:
        raise ValueError("Too many notes")
    if review == "balanced":
        apply_balanced_review(data, baseline, candidate, evidence)
    else:
        data["notes"] = add_position_evidence([dict(n) for n in notes], evidence)
    if review and review != "balanced":
        data["supported"] = sorted(consensus_indices(notes, baseline, evidence))
        data["tab"] = evidence
        if review == "strict":
            apply_consensus(data)
    path.write_text(json.dumps(data))


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]), float(sys.argv[3]), *sys.argv[4:])
