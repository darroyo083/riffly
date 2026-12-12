"""Run once per checkout with identical cached predictions. No labels enter inference."""
from collections import Counter
from pathlib import Path

from backend.riffly import tabcnn
from backend.riffly.music import Detection, FingeringSettings, tuning_for
from backend.riffly.tuning import estimate_tuning
from benchmarks.tuned_positions import evaluate, read


def compare(file, ref, expected):
    raw = read(file, '.raw.json')
    grids = [read(file, f'.grid{i}.json') for i in range(3)]
    data = dict(notes=tabcnn.add_position_evidence(raw, grids[0]),
                grids=dict(eb_hint=grids[1], d_hint=grids[2]))
    tabcnn.attach_grids(data)
    std = FingeringSettings(instrument=ref['instrument'], tuning=tuning_for('guitar'))
    args = [list(map(Detection.model_validate, raw)), file, std]
    if hasattr(tabcnn, 'grid_vote'):
        args.append(tabcnn.grid_vote(raw, grids))
    settings = estimate_tuning(*args)
    result = evaluate(raw, ref, grids[0], settings)
    predicted = 40 - settings.tuning[-1]
    result.update(files=1, correct=int(predicted == expected), wrong_shift=int(predicted != expected and predicted != 0))
    return result


def report(folder):
    groups = {False: Counter(), True: Counter()}
    for file in sorted(Path('.lab', folder).glob('*.wav')):
        if folder == 'controlgrid':
            down = 0
            source = next(Path('.lab/music-precision', split, file.name)
                          for split in ('development','confirmation','holdout','ms-independent')
                          if Path('.lab/music-precision', split, file.name).exists())
        else:
            if folder == 'grid' and Path('.lab/music-precision/development', file.stem[:-2]+'.wav').exists():
                continue
            down = int(file.stem[-1])
            source = file
        groups[bool(down)].update(compare(file, read(source,'.reference.json'), down))
    for shifted, row in groups.items():
        if row:
            print(folder, 'shifted' if shifted else 'standard', dict(row), flush=True)


if __name__ == '__main__':
    for name in ('grid', 'gridblind', 'controlgrid', 'validation3', 'validation4'):
        report(name)
