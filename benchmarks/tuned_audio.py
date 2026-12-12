"""Run in the local GPU image with transposed WAVs, without downloading models."""
from pathlib import Path
import json
import sys


def prepare(root, folders=('generalization-holdout', 'generalization-confirmation', 'music-precision/development')):
    import soxr
    import soundfile as sf
    root.mkdir(exist_ok=True, parents=True)
    for folder in folders:
        for file in sorted((Path('.lab') / folder).glob('*.wav')):
            samples, rate = sf.read(file)
            for down in (1, 2):
                ratio = 2 ** (down / 12)
                stem = root / f'{file.stem}-{down}'
                sf.write(stem.with_suffix('.wav'), soxr.resample(samples, rate, rate * ratio), rate)
                ref = json.loads(file.with_suffix('.reference.json').read_text(encoding="utf-8-sig"))
                for note in ref['notes']:
                    note['start'] *= ratio
                    note['end'] *= ratio
                    note['pitch'] -= down
                ref['bpm'] = round((ref['bpm'] or 120)/ratio)
                stem.with_suffix('.reference.json').write_text(json.dumps(ref))


def infer(root):
    import torch
    import soundfile as sf
    from dettato import Dettato
    from riffly.providers import pitch_range
    torch.set_num_threads(2)
    engine = Dettato.from_pretrained('cuda')
    for file in sorted(root.glob('*.wav')):
        duration = sf.info(file).duration
        result = engine.transcribe(str(file))
        notes = [dict(pitch=int(p), start=float(s), end=min(duration,float(e)))
                 for t in result.tracks if not t.is_drum for s,e,p,_ in t.notes
                 if int(p) in pitch_range('guitar') and 0 <= s < min(e,duration)]
        file.with_suffix('.raw.json').write_text(json.dumps(notes))
        print(file.stem,len(notes), flush=True)


def controls(root):
    import shutil
    root.mkdir(exist_ok=True, parents=True)
    for split in ('development', 'holdout', 'ms-independent', 'confirmation'):
        for file in Path('.lab/music-precision', split).glob('*.wav'):
            target = root / file.name
            shutil.copyfile(file, target)
            for item, suffix in [('dettato', 'raw'), ('tabcnn', 'grid0')]:
                source = file.with_suffix(f'.{item}.json')
                notes = json.loads(source.read_text(encoding="utf-8-sig"))['notes']
                target.with_suffix(f'.{suffix}.json').write_text(json.dumps(notes))


def grids(root):
    from riffly.tabcnn import tabcnn_notes
    for file in sorted(root.glob('*.wav')):
        for down in (0, 1, 2):
            target = file.with_suffix(f'.grid{down}.json')
            if not target.exists():
                notes = tabcnn_notes(file, '/app/models/tabcnn-gpfx.onnx', down=down)
                target.write_text(json.dumps(notes))


if __name__ == '__main__':
    {'prepare':prepare, 'infer':infer, 'controls':controls, 'grids':grids,
     'blind':lambda root: prepare(root, ('practice-holdout',))}[sys.argv[1]](Path(sys.argv[2]))
