"""Evaluate tuning inference separately from note detection on local captures."""
from pathlib import Path
import json
from tempfile import TemporaryDirectory

import numpy as np
import soundfile as sf

from backend.riffly.music import Detection, default_fingering
from backend.riffly.pipeline import arrange_score
from backend.riffly.tuning import estimate_tuning

ROOT = Path('.lab/music-precision')
STANDARD = default_fingering('guitar')


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))["notes"]


def controls():
    total = switches = 0
    for folder in ('holdout', 'ms-independent', 'confirmation', 'development'):
        for file in sorted((ROOT / folder).glob('*.dettato.json')):
            audio = file.with_name(file.name.replace('.dettato.json', '.wav'))
            events = [Detection.model_validate(n) for n in read(file)]
            switches += estimate_tuning(events, audio, STANDARD) != STANDARD
            total += 1
    print('Standard recordings', total, 'switches', switches)


def passage(source, down, path):
    # Reorder recorded attacks by reference pitch. Clips can contain other
    # ringing strings. Resampling emulates transposition, not string tension.
    base = ROOT / source
    samples, sr = sf.read(base.with_suffix('.wav'), always_2d=True)
    reference = read(base.with_suffix('.reference.json'))
    pedal = next(p for p in (59, 55, 50, 45) if any(n['pitch'] == p and n['fret'] == 0
                 and n['end']-n['start'] >= .11 for n in reference))
    others = sorted({n['pitch'] for n in reference if n['pitch'] > pedal and n['end']-n['start'] >= .11})
    low = [n for n in reference if n['pitch'] == 40 and n['end']-n['start'] >= .11]
    pitches = [40]*8 + [p for i in range(10) for p in (pedal, others[i % len(others)])]
    audio = np.zeros((sr*9, samples.shape[1]))
    notes = []
    for i, pitch in enumerate(pitches):
        pool = low if pitch == 40 else [n for n in reference if n["pitch"] == pitch and
            n["end"]-n["start"] >= .11 and (pitch != pedal or n['fret'] == 0)]
        note = pool[i % len(pool)]
        start = i*.7 if i<8 else 6+(i-8)*.13
        length = min(note["end"]-note["start"], .22 if i<8 else .105)
        x = np.arange(int(sr*length)) * 2**(-down/12) + sr*note["start"]
        block = samples[np.minimum(np.round(x).astype(int), len(samples)-1)]
        audio[round(start*sr):round(start*sr)+len(block)] = block
        notes.append(Detection(start=start,end=start+length,pitch=pitch-down))
    sf.write(path,audio,sr)
    estimate = estimate_tuning(notes,path,STANDARD)
    if not down:
        for delta in (1, 2):
            incorrect = [n.model_copy(update={"pitch": n.pitch - delta}) for n in notes]
            assert estimate_tuning(incorrect, path, STANDARD) == STANDARD, (source, delta)
    result = arrange_score(notes,120,estimate)
    opens = sum(n.fret == 0 and estimate.tuning[n.string-1] == pedal-down for n in result.notes)
    print(source, 'shift', -down, 'estimated', estimate.tuning[-1]-40, 'pedal', pedal, 'open', opens, '/10')


if __name__ == '__main__':
    controls()
    with TemporaryDirectory() as temp:
        for folder in ('confirmation/guitarset-350', 'confirmation/guitarset-260',
                       'confirmation/guitarset-280', 'holdout/guitarset-344',
                       '../generalization-confirmation/guitarset-330',
                       '../practice-holdout/guitarset-266'):
            for shift in (0, 1, 2):
                passage(folder, shift, Path(temp) / 'test.wav')
