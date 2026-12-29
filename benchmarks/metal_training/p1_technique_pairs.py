"""Build a training-only technical corpus from the existing local P1 archive.

Uses isolated palm-muted/vibrato tones and their supplied MIDI only. The
sequences are basic randomized note exercises, not songs. One guitarist,
multiple already-recorded attacks; mixtures are controlled, not live duets.
P1 chord recordings previously held out must not become evaluation inputs
for a model trained on this corpus.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import zipfile

import numpy as np
import pretty_midi
import soundfile as sf
from math import gcd

SR=22050
SEED=72129
TECHNIQUES=('PalmMute','Vibrato')


def load_plucks(archive):
    from scipy.signal import resample_poly
    out={};stats={}
    with zipfile.ZipFile(archive) as z:
        for tech in TECHNIQUES:
            prefix='P1_techniques/'
            midi=pretty_midi.PrettyMIDI(io.BytesIO(z.read(prefix+f'midi/midi_{tech}.mid')))
            notes=sorted([n for inst in midi.instruments if not inst.is_drum for n in inst.notes],key=lambda n:n.start)
            a,sr=sf.read(io.BytesIO(z.read(prefix+f'audio/micamp/micamp_{tech}.wav')),always_2d=True,dtype='float32')
            x=a.mean(1);del a
            g=gcd(SR,sr);x=resample_poly(x,SR//g,sr//g).astype(np.float32)
            hop=round(SR*.01);energy=np.sqrt(np.mean(x[:len(x)//hop*hop].reshape(-1,hop)**2,axis=1));out[tech]=[]
            for i,n in enumerate(notes):
                # Avoid overlapping annotation, boundaries or uncertain start.
                if i and notes[i-1].end>n.start-.08:continue
                if i+1<len(notes) and notes[i+1].start<n.start+.3:continue
                cell=round(n.start*SR/hop);lo=max(0,cell-25);hi=min(len(energy),cell+26)
                if hi-lo<3:continue
                jump=np.diff(np.log(np.maximum(energy[lo:hi],1e-5)))
                observed=(lo+1+int(np.argmax(jump)))*hop/SR
                if abs(observed-n.start)>.05:continue
                # Reference remains original MIDI time, not measured energy.
                a=round(n.start*SR)-round(.07*SR)
                b=min(len(x),round(min(n.start+.72,notes[i+1].start-.08 if i+1<len(notes) else n.start+.72)*SR))
                if a<0 or b-a<.25*SR or not 28<=n.pitch<=91:continue
                sample=x[a:b].copy();peak=float(np.max(np.abs(sample)))
                if peak<.003:continue
                sample/=peak
                # Apply short edge fade to avoid artificial discontinuities.
                fade=round(.006*SR);sample[:fade]*=np.linspace(0,1,fade);sample[-fade:]*=np.linspace(1,0,fade)
                out[tech].append(dict(sample=sample,pitch=int(n.pitch),offset=n.start-a/SR,duration=float(n.end-n.start),source_index=i))
            if len(out[tech])<30:raise ValueError(f'Insufficient certified aligned plucks: {tech}')
            stats[tech]={'annotated':len(notes),'accepted':len(out[tech]),'distinct_pitch_count':len({n['pitch'] for n in out[tech]})}
    return out,stats


def track(bank,rng,duration,tech,pan):
    out=np.zeros(round(duration*SR),np.float32);ref=[];t=.15;previous=None
    while t<duration-.23:
        pluck=previous if previous is not None and rng.random()<.30 else bank[tech][int(rng.integers(len(bank[tech])))]
        previous=pluck
        interval=float(rng.choice([.09,.12,.15,.18,.23,.30,.40])) if tech=='PalmMute' else float(rng.choice([.17,.23,.27,.34,.45,.55,.65]))
        at=max(0,round((t-pluck['offset'])*SR));end=min(len(out),round((t+interval-.008)*SR),at+len(pluck['sample']))
        y=pluck['sample'][:end-at].copy()
        if len(y)<.08*SR:break
        fade=min(len(y)//4,round(.008*SR));y[-fade:]*=np.linspace(1,0,fade)
        out[at:end]+=y*float(rng.uniform(.55,.95))
        start=float(at/SR+pluck['offset']);stop=float(min(end/SR,start+pluck['duration']))
        if stop>start+.015:ref.append(dict(pitch=pluck['pitch'],start=start,end=stop,attack_observed=True,end_observed=bool(stop>=start+pluck['duration']-.001),source_index=pluck['source_index'],technique=tech))
        t+=interval
    return out[:,None]*np.sqrt(np.array([(1-pan)/2,(1+pan)/2],np.float32)),ref


def dense_track(bank,rng,duration,tech,pan):
    """Rapid repeats and isolated power-chord clusters from supplied tones.

    This is controlled technique stress, not a reconstruction of music. Each
    component has an explicit local source annotation and retained onset.
    Saturation is applied *after* summing the notes of each guitar, allowing
    the expected intermodulation products to enter the test signal.
    """
    from scipy.signal import butter,sosfilt
    by={p:[r for r in bank[tech] if r['pitch']==p] for p in {r['pitch'] for r in bank[tech]}}
    out=np.zeros(round(duration*SR),np.float32);ref=[];t=.15;last=None
    while t<duration-.23:
        root=last if last is not None and rng.random()<.45 else int(rng.choice(sorted(by)))
        last=root;interval=float(rng.choice([.052,.065,.080,.095,.12,.155,.20])) if tech=='PalmMute' else float(rng.choice([.09,.12,.15,.20,.27,.34]))
        pitches=[root]
        if rng.random()<(.7 if tech=='PalmMute' else .25):
            for pitch in (root+7,root+12):
                if pitch in by:pitches.append(pitch)
        for k,pitch in enumerate(pitches):
            pluck=by[pitch][int(rng.integers(len(by[pitch])))];moment=t+k*.008
            at=max(0,round((moment-pluck['offset'])*SR));end=min(len(out),round((t+interval-.004)*SR),at+len(pluck['sample']))
            sample=pluck['sample'][:max(0,end-at)].copy()
            if len(sample)<.06*SR:continue
            fade=min(len(sample)//4,round(.005*SR));sample[-fade:]*=np.linspace(1,0,fade)
            out[at:end]+=sample*float(rng.uniform(.45,.85))
            start=float(at/SR+pluck['offset']);stop=float(min(end/SR,start+pluck['duration']))
            if stop>start+.012:ref.append(dict(pitch=pitch,start=start,end=stop,attack_observed=True,end_observed=bool(stop>=start+pluck['duration']-.001),source_index=pluck['source_index'],technique=tech))
        t+=interval
    out=np.tanh(out*float(rng.uniform(3.,7.))).astype(np.float32)
    out=sosfilt(butter(2,[80,4200],fs=SR,btype='bandpass',output='sos'),out).astype(np.float32)
    out/=max(1.,float(np.max(np.abs(out))))
    return out[:,None]*np.sqrt(np.array([(1-pan)/2,(1+pan)/2],np.float32)),sorted(ref,key=lambda n:n['start'])


def pcm(x):return np.rint(x*32767).astype(np.int32)


def generate(archive,out,count=36,dense=False):
    if not 1<=count<=300:raise ValueError('Invalid count')
    if out.exists() and any(out.iterdir()):raise ValueError('Outcome directory already contains files')
    out.mkdir(parents=True,exist_ok=True);bank,stats=load_plucks(archive);rng=np.random.default_rng(SEED);rows=[]
    for i in range(count):
        duration=10.;techs=(TECHNIQUES[i%2],TECHNIQUES[(i//2)%2]);pans=(-.65,.65) if i%4 else (0.,0.)
        make_track=dense_track if dense else track
        a,ar=make_track(bank,rng,duration,techs[0],pans[0]);b,br=make_track(bank,rng,duration,techs[1],pans[1]);target=a+b
        # Nonmusical independent colored noise, used only to challenge the
        # detector. Audio consists entirely of local isolated plucks + noise.
        from scipy.signal import butter,sosfilt
        noise=sosfilt(butter(2,[80,6000],fs=SR,btype='bandpass',output='sos'),rng.normal(size=len(a))).astype(np.float32)
        bed=np.stack([noise,np.roll(noise,3)],1);bed[:3,1]=0
        snr=(30.,18.,10.)[i%3];bed*=float(np.sqrt(np.mean(target**2)))/max(1e-7,float(np.sqrt(np.mean(bed**2))))*10**(-snr/20)
        scale=.90/max(.90,float(np.max(np.abs(a))),float(np.max(np.abs(b))),float(np.max(np.abs(target))),float(np.max(np.abs(target+bed))))
        a,b,bed=[pcm(v*scale) for v in (a,b,bed)];folder=out/f'{i:03d}';folder.mkdir()
        for k,v in [('guitar1',a),('guitar2',b),('target',a+b),('backing',bed),('mix',a+b+bed)]:
            if np.max(np.abs(v))>32767:raise ValueError('Clipping')
            sf.write(folder/f'{k}.wav',v.astype(np.int16),SR,subtype='PCM_16')
        ref={'duration':duration,'sample_rate':SR,'tracks':[{'notes':ar},{'notes':br}], 'source_group':'guitar-techs-p1','split':'train','annotation_scope':'Provided source MIDI attack times shifted with audio; truncated sustains not exact offsets'}
        (folder/'reference.json').write_text(json.dumps(ref),encoding='utf-8');rows.append(dict(path=folder.name,condition=('dense-' if dense else '')+('clean','mild','strong')[i%3],groups=['guitar-techs-p1'],techniques=techs,attacks=len(ar)+len(br),duration=duration))
    with archive.open('rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
    result={'performer':'guitar-techs-p1','source_sha256':sha,'seed':SEED,'plucks':stats,'clips':rows}
    (out/'manifest.json').write_text(json.dumps(result,indent=2));print('Local training corpus:',stats,'clips',len(rows),'attacks',sum(r['attacks'] for r in rows),flush=True)


def generate_raw(archive,out,count=12):
    """Use contiguous original takes rather than rearranged plucks."""
    from scipy.signal import resample_poly
    if count<2 or count>100 or count%2:raise ValueError('Even count between 2 and 100 required')
    if out.exists() and any(out.iterdir()):raise ValueError('Outcome directory already contains files')
    out.mkdir(parents=True,exist_ok=True);rows=[];duration=12.;length=round(SR*duration)
    with zipfile.ZipFile(archive) as z:
        for tech in TECHNIQUES:
            prefix='P1_techniques/'
            midi=pretty_midi.PrettyMIDI(io.BytesIO(z.read(prefix+f'midi/midi_{tech}.mid')))
            ns=sorted([n for inst in midi.instruments if not inst.is_drum for n in inst.notes],key=lambda n:n.start)
            x,sr=sf.read(io.BytesIO(z.read(prefix+f'audio/micamp/micamp_{tech}.wav')),always_2d=True,dtype='float32')
            g=gcd(SR,sr);x=resample_poly(x.mean(1),SR//g,sr//g).astype(np.float32)
            for i,a in enumerate(np.linspace(round(2*SR),len(x)-length-round(2*SR),count//2,dtype=int)):
                origin=a/SR;ref=[]
                for n in ns:
                    if n.end<=origin or n.start>=origin+duration:continue
                    start=max(0.,float(n.start-origin));end=min(duration,float(n.end-origin))
                    if end>start:ref.append(dict(pitch=int(n.pitch),start=start,end=end,attack_observed=bool(n.start>=origin),end_observed=bool(n.end<=origin+duration)))
                if sum(n['attack_observed'] for n in ref)<2:continue
                audio=x[a:a+length];folder=out/f'{len(rows):03d}';folder.mkdir()
                sf.write(folder/'mix.wav',audio,SR,subtype='FLOAT')
                (folder/'reference.json').write_text(json.dumps({'duration':duration,'sample_rate':SR,'tracks':[{'notes':ref}],'source_group':'guitar-techs-p1','split':'train','annotation_scope':'Contiguous original microphone take; supplied MIDI shifted by crop offset'}),encoding='utf-8')
                rows.append(dict(path=folder.name,condition='original-'+tech,groups=['guitar-techs-p1'],techniques=[tech],attacks=sum(n['attack_observed'] for n in ref),duration=duration))
    with archive.open('rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
    (out/'manifest.json').write_text(json.dumps({'performer':'guitar-techs-p1','source_sha256':sha,'clips':rows},indent=2));print('Original clips',len(rows),'attacks',sum(r['attacks'] for r in rows),flush=True)


def generate_backed(source,expanded,out,count=12):
    """Use only training backing stems, then run real production isolation."""
    m=json.loads((source/'manifest.json').read_text());train=json.loads((expanded/'manifest.json').read_text())['splits']['train']
    choices=[r for r in train if r['duration']>=10.]
    if len(choices)<count:raise ValueError('Insufficient existing training backing choices')
    if not 1<=count<=len(m['clips']):raise ValueError('Invalid backed count')
    if out.exists() and any(out.iterdir()):raise ValueError('Outcome directory already contains files')
    out.mkdir(parents=True,exist_ok=True);rng=np.random.default_rng(SEED+11);rows=[]
    ids=np.linspace(0,len(m['clips'])-1,count,dtype=int)
    for i,index in enumerate(ids):
        r=m['clips'][index];orig=source/r['path'];data=json.loads((orig/'reference.json').read_text())
        a,sr=sf.read(orig/'target.wav',always_2d=True,dtype='float32');assert sr==SR
        rr=choices[int(rng.integers(len(choices)))];b,sr=sf.read(expanded/rr['path']/'backing.wav',always_2d=True,dtype='float32');assert sr==SR and len(b)>=len(a)
        off=int(rng.integers(0,len(b)-len(a)+1));b=b[off:off+len(a)];snr=(6.,2.,-2.)[i%3]
        b*=float(np.sqrt(np.mean(a*a)))/max(1e-8,float(np.sqrt(np.mean(b*b))))*10**(-snr/20)
        scale=.92/max(.92,float(np.max(np.abs(a))),float(np.max(np.abs(b))),float(np.max(np.abs(a+b))))
        a,b=[pcm(v*scale) for v in (a,b)];folder=out/f'{i:03d}';folder.mkdir()
        for k,v in [('target',a),('backing',b),('mix',a+b)]:sf.write(folder/f'{k}.wav',v.astype(np.int16),SR,subtype='PCM_16')
        data['backing_group']=rr['backing_group'];(folder/'reference.json').write_text(json.dumps(data),encoding='utf-8')
        rows.append(dict(r,path=folder.name,condition='actual-isolation',backing_group=rr['backing_group'],backing_snr_db=snr))
    (out/'manifest.json').write_text(json.dumps(dict(performer=m['performer'],source_sha256=m['source_sha256'],clips=rows),indent=2));print('Backed training mixtures',len(rows),flush=True)


def isolate(root):
    from riffly.isolation_engine import load_engine,run_engine
    engine=load_engine('bs-roformer-6s',Path('/app/models'),'cuda',3)
    m=json.loads((root/'manifest.json').read_text())
    for i,r in enumerate(m['clips']):
        p=root/r['path'];dest=p/'isolated'
        if not (dest/'guitar.wav').is_file():run_engine(engine,p/'mix.wav',dest,('guitar',),lambda *_:None)
        if not (dest/'guitar.wav').is_file():raise RuntimeError('Missing actual isolation')
        print('P1 isolation',i+1,flush=True)


def audit(archive,root):
    with archive.open('rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
    m=json.loads((root/'manifest.json').read_text());assert m['source_sha256']==sha and m['performer']=='guitar-techs-p1'
    truth={}
    with zipfile.ZipFile(archive) as z:
        for tech in TECHNIQUES:
            midi=pretty_midi.PrettyMIDI(io.BytesIO(z.read(f'P1_techniques/midi/midi_{tech}.mid')))
            truth[tech]=sorted([n for inst in midi.instruments if not inst.is_drum for n in inst.notes],key=lambda n:n.start)
    total=0
    for r in m['clips']:
        folder=(root/r['path']).resolve();assert folder.is_relative_to(root.resolve())
        data=json.loads((folder/'reference.json').read_text());assert data['split']=='train' and data['source_group']==m['performer']
        info=sf.info(folder/'mix.wav');assert info.samplerate==SR and abs(info.duration-data['duration'])<1/SR
        if (folder/'backing.wav').is_file():
            read=lambda k:sf.read(folder/f'{k}.wav',dtype='int16')[0].astype(np.int32)
            assert np.array_equal(read('mix'),read('target')+read('backing'))
            if (folder/'guitar1.wav').is_file():assert np.array_equal(read('target'),read('guitar1')+read('guitar2'))
        count=0
        for track in data['tracks']:
            for n in track['notes']:
                assert 0<=n['start']<n['end']<=data['duration']
                if 'source_index' in n:assert n['pitch']==truth[n['technique']][n['source_index']].pitch
                count+=int(n['attack_observed'])
        assert count==r['attacks'];total+=count
    return {'clips':len(m['clips']),'attack_annotations':total,'source_sha256_verified':True,'pcm_sums_verified':True,'training_only':True}


def capture(root):
    import torch
    from dettato import Dettato
    from transfer import Adapter
    from pitchnet import WORK
    from tta import input_clip
    from multitrack_teacher import reference,raw_notes
    from multitrack_event_verifier import S, maps_both,create_row,save_row
    m=json.loads((root/'manifest.json').read_text());cache=root/'events';cache.mkdir(exist_ok=True)
    torch.set_num_threads(3);device=torch.device('cuda');pipe=Dettato.from_pretrained('cuda');heads=[]
    for p in (WORK/'transfer-head.pt',S/'head.pt'):
        h=Adapter(pipe.transcriber.channels).to(device);h.load_state_dict(torch.load(p,weights_only=True,map_location=device));heads.append(h.eval())
    policy=json.loads((S/'frozen.json').read_text())['policy']
    for i,r in enumerate(m['clips']):
        dest=cache/f'train-{i:03d}.json'
        if dest.exists() and dest.with_suffix('.npz').exists():continue
        folder=root/r['path'];path=folder/('isolated/guitar.wav' if r['condition']=='actual-isolation' else 'mix.wav');ref,meta=reference(folder);duration=meta['duration'];x=input_clip(path)
        raw=raw_notes(pipe,path,duration);p,q=maps_both(pipe.transcriber,heads,x,device);p,q=[v.astype(np.float16).astype(np.float32) for v in (p,q)]
        row=create_row(dest.stem,'clean',dict(reference=ref,raw=raw,duration=duration),p,q,x,policy)
        row.update(condition='technique-'+r['condition'],domain='technique',groups=r['groups']);save_row(row,dest)
        print('P1 events',i+1,len(row['pool']),int(row['y'].sum()),flush=True)


if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--archive',type=Path);ap.add_argument('--out',type=Path,required=True);ap.add_argument('--count',type=int,default=36);ap.add_argument('--capture',action='store_true');ap.add_argument('--raw',action='store_true');ap.add_argument('--backed',type=Path);ap.add_argument('--expanded',type=Path);ap.add_argument('--isolate',action='store_true');ap.add_argument('--dense',action='store_true');ap.add_argument('--audit',action='store_true');a=ap.parse_args()
    if a.audit:print(json.dumps(audit(a.archive,a.out)))
    elif a.capture:capture(a.out)
    elif a.isolate:isolate(a.out)
    elif a.backed:generate_backed(a.backed,a.expanded,a.out,a.count)
    elif a.raw:generate_raw(a.archive,a.out,a.count)
    else:generate(a.archive,a.out,a.count,dense=a.dense)
