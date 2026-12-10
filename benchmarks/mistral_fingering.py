"""Bounded opt-in Mistral experiments. Reads the key only from the environment or .env."""
import argparse
import base64
import io
import json
import os
import time
from pathlib import Path

import httpx
import soundfile as sf

from backend.riffly.fingering import candidate_positions, finger_notes, physically_playable
from backend.riffly.music import Detection, FingeringSettings, tuning_for
from benchmarks.fingering_compare import f1, match

MODELS = ("mistral-small-2603", "mistral-medium-2604", "mistral-large-4")
SYMBOLIC_CLIPS = ("guitarset-180", "guitarset-181", "guitarset-258", "egset-02", "egset-03", "egset-06")
AUDIO_CLIPS = ("egset-01", "egset-02", "egset-03", "egset-05")
TUNING = tuning_for("guitar")


def api_key():
    if key := os.getenv("MISTRAL_API_KEY"):
        return key
    for line in Path(".env").read_text(encoding="utf-8-sig").splitlines():
        name, _, value = line.partition("=")
        if name.strip().removeprefix("export ") == "MISTRAL_API_KEY":
            return value.strip().strip("\"'")
    raise SystemExit("MISTRAL_API_KEY ausente")


def predict(client, model, content, max_tokens):
    start = time.monotonic()
    response = client.post("https://api.mistral.ai/v1/chat/completions", json={
        "model": model, "messages": [{"role": "user", "content": content}],
        "temperature": 0, "max_tokens": max_tokens, "response_format": {"type": "json_object"},
    })
    result = {"http": response.status_code, "seconds": round(time.monotonic() - start, 3)}
    if response.is_success:
        body = response.json()
        choice = body["choices"][0]
        result.update(model=body["model"], usage=body["usage"], finish=choice["finish_reason"])
        try:
            return result, json.loads(choice["message"]["content"])
        except (ValueError, TypeError):
            return {**result, "invalid_json": True}, {}
    return result, {}


def score_locations(notes, placements, instrument):
    exact, valid, violations = 0, 0, 0
    active = []
    for index, note in enumerate(notes):
        pitch = note["pitch"]
        allowed = candidate_positions(pitch, TUNING)
        str_num = placements[index] if index < len(placements) else None
        location = next((pos for pos in allowed if pos[0] == str_num), None)
        if not location:
            continue
        exact += (note["string"], note["fret"]) == location
        valid += 1
        active = [(end, pos) for end, pos in active if end > note["start"]]
        if not physically_playable(tuple(pos for _, pos in active) + (location,), instrument):
            violations += 1
        active.append((note["end"], location))
    return {"exact": exact, "valid": valid, "physical_violations": violations, "reference": len(notes)}


def symbolic(client, model, ref, expanded=False):
    notes = ref["notes"][:16]
    points = [[n["pitch"], round(n["start"], 3), round(n["end"], 3),
               [s for s, _ in candidate_positions(n["pitch"], TUNING)]] for n in notes]
    prompt = (
        f"Finger this {ref['instrument']} guitar passage as a real guitarist. Standard tuning "
        "strings 1 to 6 MIDI [64,59,55,50,45,40]. One string can sustain at most one note at a time. "
        "Choose a natural hand position for the entire phrase; consider conventional chord grips and voice leading. "
        "Inputs are [MIDI pitch,onset,release,valid strings]. Choose one valid string per input. "
        "Return only JSON {\"strings\":[...]} with one integer per note in the given order. Notes: "
        + json.dumps(points, separators=(",", ":"))
    )
    result, output = predict(client, model, prompt, 1200 if expanded else 180)
    if not result.get("usage"):
        return result
    settings = FingeringSettings(instrument=ref["instrument"], tuning=TUNING)
    baseline = finger_notes([Detection.model_validate(n) for n in notes], settings).notes
    selected = {(n.start, TUNING[n.string - 1] + n.fret): n.string for n in baseline}
    placements = output.get("strings", [])
    if not isinstance(placements, list):
        placements = []
    return {**result, **score_locations(notes, placements, ref["instrument"]),
            "algorithm": score_locations(notes, [selected.get((note["start"], note["pitch"])) for note in notes],
                                         ref["instrument"])}


def audio(client, ref, path, expanded=False):
    length = 6
    out = io.BytesIO()
    with sf.SoundFile(path) as source:
        waveform = source.read(int(length * source.samplerate), dtype="float32")
        sf.write(out, waveform, source.samplerate, format="WAV", subtype="PCM_16")
    prompt = (
        "Transcribe only distinct guitar notes from this recording. Return JSON with an array 'notes' "
        "containing objects with numerical 'pitch' (MIDI integer), 'start' (seconds from audio start), "
        "'end' (seconds) and optional 'technique' (bend, slide, vibrato, hammer_on, pull_off, palm_mute). "
        "Use only audible evidence and omit a technique when uncertain. Include simultaneous notes separately."
    )
    if expanded:
        prompt = (
            "Return a compact JSON object with up to 48 guitar notes audible in this recording. "
            'Example: {"notes":[[52,0.12,0.35,""],[58,0.4,0.7,"bend"]]}. Each entry is [MIDI pitch, '
            "start seconds, end seconds, technique or empty string]. Only use confirmed notes and techniques. "
            "Allowed technique labels: bend, slide, vibrato, hammer_on, pull_off, palm_mute."
        )
    content = [{"type": "input_audio", "input_audio": base64.b64encode(out.getvalue()).decode("ascii")},
               {"type": "text", "text": prompt}]
    result, output = predict(client, "voxtral-small-2507", content, 1200 if expanded else 850)
    if not result.get("usage"):
        return result
    notes = []
    reported = {}
    for item in output.get("notes", []) if isinstance(output.get("notes"), list) else []:
        try:
            if expanded and isinstance(item, list) and len(item) == 4:
                item = dict(zip(("pitch", "start", "end", "technique"), item))
            note = Detection.model_validate(item)
            if note.start < length:
                notes.append(note.model_dump())
                if tech := item.get("technique"):
                    reported[str(tech)] = reported.get(str(tech), 0) + 1
        except (ValueError, AttributeError):
            continue
    reference = [note for note in ref["notes"] if note["start"] < length]
    return {**result, "reference": len(reference), "predicted": len(notes),
            "note_f1": round(f1(len(match(reference, notes)), len(reference) + len(notes)), 4),
            "techniques_reported": reported}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=Path(".lab/fingering"))
    parser.add_argument("--run", choices=("symbolic", "audio"), required=True)
    parser.add_argument("--model", choices=MODELS)
    parser.add_argument("--expanded", action="store_true")
    args = parser.parse_args()
    # Fixed clip sets. Output is bounded per request, including the expanded prompts.
    cases = SYMBOLIC_CLIPS if args.run == "symbolic" else AUDIO_CLIPS
    with httpx.Client(timeout=45, headers={"Authorization": f"Bearer {api_key()}"}) as client:
        for case in cases:
            ref = json.loads((args.folder / f"{case}.reference.json").read_text(encoding="utf-8"))
            for model in ((args.model,) if args.model else MODELS) if args.run == "symbolic" else ("voxtral-small-2507",):
                result = symbolic(client, model, ref, args.expanded) if args.run == "symbolic" else audio(
                    client, ref, args.folder / f"{case}.wav", args.expanded)
                print(json.dumps({"case": case, "requested_model": model, **result}), flush=True)
                if result["http"] in (401, 402, 429):
                    return


if __name__ == "__main__":
    main()
