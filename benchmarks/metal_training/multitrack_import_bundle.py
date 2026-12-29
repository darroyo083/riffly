"""Import a user-supplied aligned two-guitar training/evaluation bundle.

Required local files: guitar1.wav, guitar2.wav, guitar1.mid, guitar2.mid.
Optional: backing.wav (no target guitars). WAVs must begin at the same time and
have the same duration. MIDI tracks must already be aligned to the WAVs;
this importer never guesses missing notes or adjusts timing to a model.
A source group belongs to exactly one split. No network or original-file edits.
"""
from pathlib import Path
import argparse,hashlib,json,math,re,tempfile,time
import numpy as np
import soundfile as sf
import pretty_midi

SR=22050
SPLITS=('train','validation','test')

def hash_file(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def audio(path):
    x,sr=sf.read(path,dtype='float32',always_2d=True)
    if x.shape[1] not in (1,2) or not np.isfinite(x).all() or len(x)<sr:
        raise ValueError(f'Unsupported audio shape or length: {path.name}')
    if sr!=SR:
        from scipy.signal import resample_poly
        g=math.gcd(sr,SR);x=resample_poly(x,SR//g,sr//g,axis=0).astype(np.float32)
    if x.shape[1]==1:x=np.repeat(x,2,axis=1)
    return x

def labels(path,duration):
    m=pretty_midi.PrettyMIDI(str(path))
    if any(i.is_drum for i in m.instruments):
        raise ValueError(f'Drum tracks in guitar reference: {path.name}')
    notes=[]
    for i in m.instruments:
        for n in i.notes:
            if not (0<=n.pitch<128 and math.isfinite(n.start) and math.isfinite(n.end)
                    and 0<=n.start<n.end<=duration+.001):
                raise ValueError(f'Reference exceeds or is not aligned to audio: {path.name}')
            notes.append(dict(pitch=int(n.pitch),start=float(n.start),end=min(duration,float(n.end)),
                              attack_observed=True,end_observed=True))
    if not notes or any(n['end']<=n['start'] for n in notes):
        raise ValueError(f'No valid guitar note events in {path.name}')
    return sorted(notes,key=lambda n:(n['start'],n['pitch'],n['end']))

def retry_windows_sharing(operation):
    """Retry only transient sharing/access violations; never ignore failures."""
    for delay in (.05,.1,.2,.4,.8,None):
        try:return operation()
        except PermissionError as exc:
            if delay is None or getattr(exc,'winerror',None) not in (5,32,33):raise
            time.sleep(delay)


def publish_directory(source,dest):
    # Windows Defender/indexing can briefly hold newly created WAV handles.
    # Do not replace an existing bundle, even if a retry becomes necessary.
    def move():
        if dest.exists():raise ValueError('The bundle already exists')
        return source.rename(dest)
    return retry_windows_sharing(move)


def import_bundle(source,output,group,split):
    """Import without changing source paths, existing bundles or split assignments."""
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,79}',group) or split not in SPLITS:
        raise ValueError('Group must be a short stable recording/artist identifier')
    source=source.resolve()
    output=output.resolve()
    if source==output or output.is_relative_to(source):
        raise ValueError('Output must not be inside the original source bundle')
    required=[source/f'guitar{i}.{ext}' for i in (1,2) for ext in ('wav','mid')]
    if not all(p.is_file() for p in required):
        raise ValueError('Both WAVs and both aligned MIDI files are required')
    hashes=[hash_file(source/f'guitar{i}.wav') for i in (1,2)]
    if hashes[0]==hashes[1]:raise ValueError('The two guitar recordings are identical files')
    group_key=group.casefold()
    manifest=output/'manifest.json'
    data=json.loads(manifest.read_text()) if manifest.exists() else {'version':1,'bundles':[]}
    for r in data['bundles']:
        if r['group'].casefold()==group_key and r['split']!=split:
            raise ValueError('This source group already belongs to a different split')
        if set(hashes)&set(r['source_sha256']):
            raise ValueError('A source audio file is already present; do not duplicate or cross splits')
    a,b=[audio(source/f'guitar{i}.wav') for i in (1,2)]
    backing=audio(source/'backing.wav') if (source/'backing.wav').is_file() else np.zeros_like(a)
    lens=[len(a),len(b),len(backing)]
    if max(lens)-min(lens)>round(SR*.001):
        raise ValueError('All WAV files must be aligned with the same duration (within 1 ms)')
    n=min(lens);a,b,backing=[x[:n] for x in (a,b,backing)]
    if max(float(np.max(np.abs(a))),float(np.max(np.abs(b))))<1e-5 or min(float(np.std(a)),float(np.std(b)))<1e-6:
        raise ValueError('A guitar stem is silent')
    refs=[labels(source/f'guitar{i}.mid',n/SR) for i in (1,2)]
    peak=max(float(np.max(np.abs(x))) for x in (a,b,backing,a+b,a+b+backing))
    scale=min(1.,.92/max(1e-9,peak))
    a,b,c=[np.rint(x*scale*32767).astype(np.int32) for x in (a,b,backing)]
    uid=hashlib.sha256(''.join(hashes).encode()).hexdigest()[:16]
    dest=output/split/uid
    if dest.exists():raise ValueError('The bundle already exists')
    dest.parent.mkdir(parents=True,exist_ok=True)
    # Stage in an adjacent temporary directory; atomic rename only when complete.
    with tempfile.TemporaryDirectory(prefix='.intake-',dir=dest.parent) as temp:
        p=Path(temp)/'bundle';p.mkdir()
        for name,x in [('guitar1',a),('guitar2',b),('target',a+b),('backing',c),('mix',a+b+c)]:
            assert np.max(np.abs(x))<32768
            sf.write(p/(name+'.wav'),x.astype(np.int16),SR,subtype='PCM_16')
        reference={'sample_rate':SR,'duration':n/SR,'split':split,'source_group':group,
                   'tracks':[{'name':f'Guitar {i+1}','notes':v} for i,v in enumerate(refs)],
                   'evaluation':{'ignore_start_seconds':.0,'ignore_end_seconds':.0,
                    'annotation_scope':'provided aligned MIDI; importer does not verify audible score completeness'}}
        (p/'reference.json').write_text(json.dumps(reference),encoding='utf8')
        for i in (1,2):
            (p/f'guitar{i}.mid').write_bytes((source/f'guitar{i}.mid').read_bytes())
        publish_directory(p,dest)
    row={'id':uid,'path':dest.relative_to(output).as_posix(),'split':split,'group':group,
         'source_sha256':hashes,'duration':n/SR,'note_counts':[len(x) for x in refs]}
    data['bundles'].append(row)
    pending=manifest.with_suffix('.tmp');pending.write_text(json.dumps(data,indent=2),encoding='utf8');retry_windows_sharing(lambda:pending.replace(manifest))
    return row

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('bundle',type=Path)
    ap.add_argument('--output',type=Path,default=Path('.lab/metal-detector/imported-pairs'))
    ap.add_argument('--group',required=True)
    ap.add_argument('--split',choices=SPLITS,default='test')
    args=ap.parse_args()
    row=import_bundle(args.bundle,args.output,args.group,args.split)
    print(json.dumps({k:row[k] for k in ('id','split','duration','note_counts')},indent=2))

if __name__=='__main__':main()

