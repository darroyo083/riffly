"""Expand the local annotated guitar mixture corpus, source-group safely.

Two target tracks are ONLY transforms of existing authorized local recordings.
Electric performances remain distinguished from processed acoustic performances.
Actual local non-guitar backing stems supply independently partitioned
interference; validation uses procedural non-musical noise instead. No
external audio or generated/reconstructed song parts. Exact target stems,
full mix and imperfect-separation simulation are stored separately.
"""
import json,math,hashlib,collections,struct
from pathlib import Path
from fractions import Fraction
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly,butter,sosfilt,stft,istft
from scipy.ndimage import gaussian_filter
from multitrack_pairs import read,crop,compatible,midi_track,ROOT,WORK,SR

OUT=WORK/'expanded-pairs-v2'
SEED=908172
COUNTS={'train':(48,80,32),'validation':(8,12,4),'test':(12,20,8)}
DEVELOPMENT=('fingering','v3src','grid','validation3','validation4','music-precision/development','e6-acoustic','e26-check/single','e19-check/comp','e18-check/single','e18-check/comp','e18-check/eg')
CONDITIONS=('clean','mild','strong')

def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def extra_sources(manifest):
    """Use additional full-length excerpts only for already assigned groups."""
    import re
    known={r['group']:(s,r['instrument']) for s in manifest for r in manifest[s] if s in COUNTS}
    # Explicit extension list only; never scan or train from a reserved folder.
    result={s:list(manifest[s]) for s in COUNTS}
    seen={r['audio'] for s in COUNTS for r in result[s]}
    for folder in DEVELOPMENT:
        for p in (ROOT/folder).glob('*.reference.json'):
            match=re.match(r'(guitarset-\d+|egset-\d+|guitar-techs-p\d+-\d+)',p.name,re.I)
            if not match:continue
            g=match[1].lower()
            if g not in known or known[g][0]!='train':continue
            w=p.with_name(p.name.removesuffix('.reference.json')+'.wav')
            rel=w.relative_to(ROOT).as_posix()
            if rel in seen or not w.is_file():continue
            try:
                meta=json.loads(p.read_bytes());info=sf.info(w);ns=meta['notes']
                if not 6<=info.duration<=95 or len(ns)<6 or meta.get('instrument')!=known[g][1]:continue
                if max(n['end'] for n in ns)>info.duration+.25:continue
                row={'audio':rel,'reference':p.relative_to(ROOT).as_posix(),'group':g,
                     'instrument':known[g][1],'duration':info.duration,'notes':len(ns)}
            except (OSError,ValueError,KeyError,RuntimeError):continue
            seen.add(rel);result['train'].append(row)
    return result

def source_groups(rows):
    by=collections.defaultdict(list)
    for r in rows:by[r['group']].append(r)
    result=[]
    for group,variants in by.items():
        # Prefer actual full, unshifted audio; preserve recording identity.
        ranked=sorted(variants,key=lambda r:('grid/' in r['audio'], -r.get('duration',0),r['audio']))
        for r in ranked:
            x,n=read(r)
            if len(x)<6*SR or len(n)<6:continue
            hist=np.bincount([int(a['pitch'])%12 for a in n],minlength=12).astype(float);hist/=max(1,hist.sum())
            ts=np.sort(np.unique(np.round([a['start'] for a in n],2)));ioi=np.diff(ts);ioi=ioi[(ioi>.045)&(ioi<1.)]
            result.append(dict(row=r,x=x,notes=n,chroma=hist,spacing=float(np.median(ioi)) if len(ioi) else .25))
            break
    return result

def transpose(src,rng,shift):
    if not shift:return src,0.,1.
    ratio=Fraction(2**(shift/12)).limit_denominator(512)
    # Exact rational resampling time transform, no generative melody.
    x=resample_poly(src['x'],ratio.denominator,ratio.numerator).astype(np.float32)
    k=ratio.denominator/ratio.numerator
    notes=[dict(n,pitch=int(n['pitch'])+shift,start=n['start']*k,end=n['end']*k) for n in src['notes'] if 0<=int(n['pitch'])+shift<128]
    # Original string/fret is not evidence after pitch transposition.
    notes=[{k:v for k,v in n.items() if k not in ('string','fret','position')} for n in notes]
    return dict(src,x=x,notes=notes),shift,k

def tone_mix(src,rng,length,offset,tone,pan,gain,shift):
    transformed,semi,ratio=transpose(src,rng,shift)
    x,notes,meta=crop(transformed,rng,length,offset,tone)
    # Optional amp-like cabinet filtering and very short reflections. The
    # direct attack remains at the exact mapped time; no missing notes created.
    if rng.random()<.45:
        d=round(rng.uniform(.004,.013)*SR);echo=np.pad(x,(d,0))[:len(x)]
        x=x+rng.uniform(.04,.18)*echo
    stereo=x[:,None]*np.sqrt(np.array([(1-pan)/2,(1+pan)/2],np.float32))[None,:]*gain
    meta.update(original_instrument=src['row']['instrument'],pan=pan,gain=gain,transpose_semitones=semi,
                time_ratio=ratio,reference_scope='complete target events from supplied excerpt')
    return stereo.astype(np.float32),notes,meta

def unit(x):
    return x/max(1e-6,float(np.sqrt(np.mean(x*x))))

def backing_sources():
    # Existing project-local multitrack accompaniment, not external retrieval.
    # Group assignment is frozen before generating mixtures.
    folders=sorted((ROOT/'sources/raw').iterdir())
    assert len(folders)>=2
    raw={}
    for split,p in [('train',folders[0]),('test',folders[1])]:
        stems=[]
        for pattern in ('*BassDI*.wav','*Overheads*.wav','*LeadVox1*.wav'):
            f=next(p.glob(pattern),None)
            if f:
                # Read only requested accompaniment tracks. Some microphone
                # tracks may include incidental guitar bleed; labels denote
                # the two explicitly supplied target guitars.
                x,sr=sf.read(f,dtype='float32',always_2d=True);x=x.mean(1)
                if sr!=SR:
                    ratio=Fraction(SR,sr);x=resample_poly(x,ratio.numerator,ratio.denominator).astype(np.float32)
                stems.append(x)
        assert stems
        raw[split]=(p.name,stems)
    assert raw['train'][0]!=raw['test'][0]
    return raw

def backing(split,sources,rng,N):
    if split=='validation':
        # Non-musical colored noise and short percussive bursts, no score.
        a=rng.normal(size=N).astype(np.float32)
        a=sosfilt(butter(2,[80,5500],btype='bandpass',fs=SR,output='sos'),a)
        b=np.zeros(N,np.float32)
        for t in rng.integers(0,N,size=max(1,int(N/SR*5))):
            length=min(N-t,int(.12*SR));u=np.arange(length)/SR
            b[t:t+length]+=rng.normal(size=length)*np.exp(-u/.025)
        return unit((.2*a+b).astype(np.float32)),'procedural-noise'
    label,stems=sources[split];n=min(map(len,stems))
    start=int(rng.integers(0,max(1,n-N)))
    out=sum(float(rng.uniform(.4,1.)) * unit(x[start:start+N]) for x in stems)
    return unit(out.astype(np.float32)),label

def simulated_observed(target,bed,cond,rng):
    # Guitar-only target with smooth masks and independent background leakage.
    n=len(target);q=[]
    strength={'clean':.04,'mild':.15,'strong':.28}[cond]
    for ch in range(2):
        f,t,z=stft(target[:,ch],fs=SR,nperseg=1024,noverlap=768)
        a=gaussian_filter(rng.normal(size=z.shape).astype(np.float32),(8,9))
        a=(a-a.mean())/max(1e-6,float(a.std()))
        gain=np.clip(.92+strength*a,.36 if cond=='strong' else .60,1.08)
        _,x=istft(z*gain,fs=SR,nperseg=1024,noverlap=768)
        q.append(np.pad(x[:n],(0,max(0,n-len(x)))))
    guitar=np.stack(q,axis=1).astype(np.float32)
    snr=float(rng.uniform(*{'clean':(27,35),'mild':(17,25),'strong':(9,16)}[cond]))
    noise=unit(bed)*float(np.sqrt(np.mean(guitar*guitar)))*10**(-snr/20)
    return guitar,noise,snr

def pcm(x):
    return np.rint(x*32767).astype(np.int32)

def write_complete_midi(path,tracks):
    """Preserve overlapping same-pitch events using separate MIDI channels.

    Assignment uses only the exact notes already supplied in the reference.
    The JSON keeps original guitar identity; extra MIDI voices belong to
    the same named guitar. Avoid MIDI percussion channel 9.
    """
    parts=[];channels=iter([i for i in range(16) if i!=9])
    for guitar,notes in enumerate(tracks,1):
        voices=[];ends=[]
        for n in sorted((n for n in notes if n['attack_observed']),key=lambda z:(z['start'],z['pitch'],z['end'])):
            pitch=int(n['pitch']);start=round(n['start']*1920);end=max(start+1,round(n['end']*1920))
            index=next((i for i,v in enumerate(ends) if v.get(pitch,-1)<=start),None)
            if index is None:index=len(voices);voices.append([]);ends.append({})
            voices[index].append(n);ends[index][pitch]=end
        for i,ns in enumerate(voices,1):
            channel=next(channels,None)
            if channel is None:raise ValueError("Too many overlapping MIDI voices")
            parts.append(midi_track(ns,channel,f'Guitar {guitar} voice {i}'))
    tempo=b'\x00\xff\x51\x03\x07\xa1\x20\x00\xff\x2f\x00'
    blob=b'MThd'+struct.pack('>IHHH',6,1,1+len(parts),960)+b'MTrk'+struct.pack('>I',len(tempo))+tempo+b''.join(parts)
    path.write_bytes(blob)


def make_case(path,src,rng,idx,split,sources,kind):
    cond=CONDITIONS[idx%3]
    sh=[int(rng.choice([0,0,0,-2,-3,-5,-7,2])) for _ in src]
    # New test cases do not reuse developmental recordings. All pitch changes
    # are declared exactly in the target reference.
    duration=min(12.,min(len(s['x'])/SR*min(1.,2**(-k/12)) for s,k in zip(src,sh)))
    duration=math.floor(duration*4)/4
    N=round(duration*SR)
    if N<5.5*SR:raise ValueError('short source')
    pans=([0.,0.] if idx%5==0 else [float(rng.uniform(-.9,-.08)),float(rng.uniform(.08,.9))])
    stems=[];tracks=[];spec=[]
    for j,s in enumerate(src):
        tone=str(rng.choice(['clean','crunch','drive'])) if s['row']['instrument']=='electric' else str(rng.choice(['crunch','drive','drive']))
        x,n,m=tone_mix(s,rng,duration,.10 if j==0 else float(rng.choice([.08,.14,.22,.35])),tone,pans[j],float(rng.uniform(.65,1.25)),sh[j])
        if sum(z['attack_observed'] for z in n)<5:raise ValueError('insufficient observed attacks')
        stems.append(x);tracks.append(n);spec.append(m)
    target=stems[0]+stems[1]
    bed,backgroup=backing(split,sources,rng,N)
    bed=np.stack([bed,np.roll(bed,2)],axis=1);bed[:2,1]=0
    full_bed=unit(bed)*float(np.sqrt(np.mean(target*target)))*10**(-float(rng.uniform(-2,8))/20)
    observed_guitar,bleed,snr=simulated_observed(target,bed,cond,rng)
    peak=max(float(np.max(np.abs(v))) for v in [*stems,target,full_bed,target+full_bed,observed_guitar,bleed,observed_guitar+bleed])
    scale=min(1.,.92/max(1e-6,peak))
    a,b,c,g,h=[pcm(v*scale) for v in [*stems,full_bed,observed_guitar,bleed]]
    waves={'guitar1':a,'guitar2':b,'target':a+b,'backing':c,'mix':a+b+c,
           'observed_target':g,'observed_bleed':h,'observed':g+h}
    path.mkdir(parents=True,exist_ok=True)
    for key,v in waves.items():
        assert abs(v).max()<32768
        sf.write(path/(key+'.wav'),v.astype(np.int16),SR,subtype='PCM_16')
    readpcm=lambda key:sf.read(path/(key+'.wav'),dtype='int16')[0].astype(np.int32)
    assert np.array_equal(readpcm('target'),readpcm('guitar1')+readpcm('guitar2'))
    assert np.array_equal(readpcm('mix'),readpcm('target')+readpcm('backing'))
    assert np.array_equal(readpcm('observed'),readpcm('observed_target')+readpcm('observed_bleed'))
    assert all(0<=n['start']<n['end']<=duration+1e-6 for ns in tracks for n in ns)
    meta={'sample_rate':SR,'duration':duration,'split':split,'condition':cond,'kind':kind,
          'tracks':[dict(name=f'Guitar {i+1}',notes=ns,source=s) for i,(ns,s) in enumerate(zip(tracks,spec))],
          'backing_group':backgroup,'simulated_leakage_snr_db':snr,
          'evaluation':{'ignore_start_seconds':.25,'ignore_end_seconds':.1,'boundary_sustain':'exclude attack_observed=false','backing_scope':'target guitar identities only; incidental microphone bleed is possible'}}
    (path/'reference.json').write_text(json.dumps(meta))
    write_complete_midi(path/'reference.mid',tracks)
    return dict(path=path.relative_to(OUT).as_posix(),groups=[s['group'] for s in spec],kind=kind,condition=cond,duration=duration,
                notes=[sum(n['attack_observed'] for n in t) for t in tracks],backing_group=backgroup,sha=sha(path/'mix.wav'))

def partner(pool,a,rng):
    b=[s for s in pool if s['row']['group']!=a['row']['group']]
    z=np.array([compatible(a,s) for s in b]);w=np.exp((z-z.max())*2);w/=w.sum()
    return b[int(rng.choice(len(b),p=w))]

def main():
    OUT.mkdir(exist_ok=True)
    m=json.loads((WORK/'manifest.json').read_text())
    m={k:m[k] for k in COUNTS}
    m=extra_sources(m);back=backing_sources()
    allrows={};groups={};source_counts={}
    for split,counts in COUNTS.items():
        rng=np.random.default_rng(SEED+{'train':0,'validation':10000,'test':20000}[split])
        ss=source_groups(m[split]);electric=[s for s in ss if s['row']['instrument']=='electric'];acoustic=[s for s in ss if s['row']['instrument']=='acoustic']
        rng.shuffle(electric);rng.shuffle(acoustic)
        assert len(electric)>=2 and len(acoustic)>=2
        groups[split]={x['row']['group'] for x in ss};source_counts[split]={'electric':len(electric),'acoustic':len(acoustic)}
        plan=[];ai=0;ei=0
        for kind,count in zip(('ee','ea','aa'),counts):
            for i in range(count):
                if kind=='ee':
                    a=electric[ei%len(electric)];ei+=1;b=partner(electric,a,rng)
                elif kind=='ea':
                    a=acoustic[ai%len(acoustic)];ai+=1;b=electric[ei%len(electric)];ei+=1
                else:
                    a=acoustic[ai%len(acoustic)];ai+=1;b=acoustic[ai%len(acoustic)];ai+=1
                    if a['row']['group']==b['row']['group']:b=partner(acoustic,a,rng)
                plan.append((kind,[a,b] if i%2 else [b,a]))
        # Mix conditions deterministically across source kinds.
        rng.shuffle(plan)
        result=[]
        for i,(kind,src) in enumerate(plan):
            path=OUT/split/f'{i:03}'
            for k in range(12):
                try:
                    row=make_case(path,src,rng,i,split,back,kind);break
                except ValueError:
                    if k==11:raise
            result.append(row)
            if (i+1)%25==0:print('created',split,i+1,flush=True)
        allrows[split]=result
        print(split,'pairs',len(result),'distinct source recordings',len(set(g for r in result for g in r['groups'])),'seconds',round(sum(r['duration'] for r in result),1),'target attacks',sum(sum(r['notes']) for r in result),flush=True)
    assert not(groups['train']&groups['validation'] or groups['train']&groups['test'] or groups['validation']&groups['test'])
    (OUT/'manifest.json').write_text(json.dumps({'version':2,'seed':SEED,'source_counts':source_counts,'source_groups':{k:sorted(v) for k,v in groups.items()},'splits':allrows},indent=2))
    print('dataset saved and all sample sums verified',flush=True)

if __name__=='__main__':main()
