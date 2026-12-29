"""Verify the expanded local corpus without revealing its notes or audio.

Checks group and source-byte disjointness, exact PCM mixture identities,
integer MIDI tick equality including overlapping unisons, and the declared
isolation subset. Reports only aggregate results.
"""
import argparse,json,hashlib
from pathlib import Path
from collections import Counter
import numpy as np
import soundfile as sf
import pretty_midi

def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def validate(root,source_root):
    m=json.loads((root/'manifest.json').read_text())
    groups={};digests={};stats={};cache={}
    for split,rows in m['splits'].items():
        groups[split]=set();digests[split]=set();notes=0;duration=0.;kinds=Counter()
        for row in rows:
            folder=root/row['path'];ref=json.loads((folder/'reference.json').read_text())
            assert folder.resolve().is_relative_to(root.resolve()) and ref['split']==split
            assert sha(folder/'mix.wav')==row['sha']
            read=lambda f:sf.read(folder/(f+'.wav'),dtype='int16')[0].astype(np.int32)
            assert np.array_equal(read('target'),read('guitar1')+read('guitar2'))
            assert np.array_equal(read('mix'),read('target')+read('backing'))
            assert np.array_equal(read('observed'),read('observed_target')+read('observed_bleed'))
            expected=[]
            for track in ref['tracks']:
                info=track['source'];groups[split].add(info['group'])
                file=(source_root/info['source']).resolve()
                assert file.is_relative_to(source_root.resolve())
                if file not in cache:cache[file]=sha(file)
                digests[split].add(cache[file])
                for n in track['notes']:
                    assert 0<=n['start']<n['end']<=ref['duration']+1e-6
                    if n['attack_observed']:
                        a=round(n['start']*1920);b=max(a+1,round(n['end']*1920))
                        expected.append((int(n['pitch']),a,b))
            midi=pretty_midi.PrettyMIDI(str(folder/'reference.mid'))
            actual=sorted((n.pitch,round(n.start*1920),round(n.end*1920)) for i in midi.instruments for n in i.notes)
            assert sorted(expected)==actual
            notes+=len(actual);duration+=ref['duration'];kinds[row['kind']]+=1
        stats[split]={'pairs':len(rows),'groups':len(groups[split]),'distinct_source_hashes':len(digests[split]),'attacks':notes,'seconds':round(duration,2),'kinds':dict(kinds)}
    splits=tuple(groups)
    for i,a in enumerate(splits):
        for b in splits[i+1:]:
            assert not groups[a]&groups[b],(a,b,'group leakage')
            assert not digests[a]&digests[b],(a,b,'identical source audio leakage')
    selected=json.loads((root/'isolation-selection.json').read_text())
    for split,ix in selected.items():
        assert len(set(ix))==len(ix)
        for i in ix:
            folder=root/m['splits'][split][i]['path']
            assert (folder/'isolated/guitar.wav').is_file()
    return {'splits':stats,'isolation':{s:len(i) for s,i in selected.items()},'group_disjoint':True,'audio_hash_disjoint':True,'midi_exact':True,'pcm_exact':True}

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--root',type=Path,required=True)
    ap.add_argument('--source-root',type=Path,required=True)
    args=ap.parse_args();print(json.dumps(validate(args.root,args.source_root),indent=2))
