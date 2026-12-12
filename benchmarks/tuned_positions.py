"""Score standard, pitch-only remapping and tuning-aligned CQT from tuned_audio."""
from collections import Counter
import json
from pathlib import Path

from backend.riffly.music import Detection, FingeringSettings, tuning_for
from backend.riffly.pipeline import arrange_score
from backend.riffly.tabcnn import add_position_evidence, attach_grids, tabcnn_notes
from backend.riffly.tuning import estimate_tuning
from benchmarks.music_precision import match, placed, reference_subsets

MODEL = Path('.lab/isolation/models/tabcnn-gpfx.onnx')


def read(file, suffix):
    return json.loads(file.with_suffix(suffix).read_text())


def predict(file, down):
    cache = file.with_suffix(f'.grid{down}.json')
    if not cache.exists():
        cache.write_text(json.dumps(tabcnn_notes(file, MODEL, down=down)))
    return json.loads(cache.read_text())


def evaluate(raw, ref, tab, settings):
    notes = add_position_evidence([dict(n) for n in raw], tab)
    events = [Detection.model_validate(n) for n in notes]
    score = arrange_score(events, ref['bpm'], settings)
    actual = placed(score.notes, settings.tuning)
    expected = ref['notes']
    pairs = match(expected, actual)
    correct = {i for i,j in pairs if expected[i]['string']==actual[j]['string']
               and expected[i]['fret']==actual[j]['fret']}
    rapid, repeat, arp, chords = reference_subsets(expected)
    opens = {i for i,n in enumerate(expected) if not n['fret']}
    return Counter(ref=len(expected), written=len(actual), hits=len(pairs), pos=len(correct),
                   opens=len(opens & correct), rapid=len(rapid & correct), repeat=len(repeat & correct),
                   arpeggio=len(arp & correct), chords=sum(g<=correct for g in chords))


def report(root):
    results = {}
    for file in sorted(root.glob('*.wav')):
        down = int(file.stem[-1])
        ref = read(file,'.reference.json')
        raw = read(file,'.raw.json')
        std = FingeringSettings(instrument=ref['instrument'], tuning=tuning_for('guitar'))
        settings = std.model_copy(update={'tuning':tuple(p-down for p in std.tuning)})
        base = predict(file,0)
        previous = estimate_tuning([Detection.model_validate(n) for n in raw], file, std)
        enriched, auto = automatic(file, raw, std)
        remapped = [n | {'fret':n['fret']+down} for n in base]
        split = 'dev' if (root.parent/'music-precision/development'/f'{file.stem[:-2]}.wav').exists() else 'test'
        for name,tab in [('base',base),('remap',remapped),('grid',predict(file,down)),
                         ('old_auto',base),('auto',base)]:
            if name == 'auto':
                row = evaluate(enriched,ref,base,auto)
            else:
                row = evaluate(raw,ref,tab,previous if name == 'old_auto' else settings)
            row.update(files=1,auto=int(auto==settings),wrong=int(auto not in (std, settings)))
            results.setdefault((split,down,name),Counter()).update(row)
        print(file.stem,flush=True)
    for key,r in sorted(results.items()):
        print(key,dict(r),round(200*r['pos']/(r['ref']+r['written']),2))


def automatic(file, raw, std):
    data = dict(notes=[dict(n) for n in raw], grids={'eb_hint':predict(file,1),'d_hint':predict(file,2)})
    attach_grids(data)
    estimated = estimate_tuning([Detection.model_validate(n) for n in data['notes']], file, std)
    return data['notes'], estimated


if __name__ == '__main__':
    controls = list(Path('.lab/controlgrid').glob('*.wav'))
    standard = FingeringSettings(instrument='electric',tuning=tuning_for('guitar'))
    print('Standard',len(controls),'switches',sum(automatic(f,read(f,'.raw.json'),standard)[1]!=standard
                                                   for f in controls))
    report(Path('.lab/grid'))
    if Path('.lab/gridblind').exists():
        report(Path('.lab/gridblind'))
