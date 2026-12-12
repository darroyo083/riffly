"""Compare identical cached Dettato and TabCNN predictions with and without repeated positions."""
from pathlib import Path
from unittest.mock import patch

from benchmarks.music_precision import load, score_case


def compare(folder, seen):
    pairs = []
    for path in sorted(folder.glob('*.reference.json')):
        if path.name in seen:
            continue
        seen.add(path.name)
        def notes(model):
            return load(path.with_name(path.name.replace('.reference.', f'.{model}.')))['notes']

        args = load(path), notes('dettato'), notes('tabcnn')
        with patch('backend.riffly.fingering.repeated_position', return_value=None):
            before = score_case(*args)
        after = score_case(*args)
        pairs.append((before, after))
        if before['positions'] != after['positions']:
            print(path.stem, before['positions'], after['positions'])
    if not pairs:
        raise FileNotFoundError(folder)
    for label, rows in zip(('before', 'after'), zip(*pairs)):
        totals = {key: sum(r[key] for r in rows) for key in ('reference', 'written', 'hits', 'positions')}
        print(folder.name, len(rows), label, totals, 'tab F1',
              round(200 * totals['positions'] / (totals['reference'] + totals['written']), 3))


if __name__ == '__main__':
    root = Path('.lab/music-precision')
    seen = set()
    for split in ('development', 'holdout', 'ms-independent', 'confirmation', '../practice-holdout'):
        compare(root / split, seen)
