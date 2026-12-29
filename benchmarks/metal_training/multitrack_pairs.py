"""Build controlled two-guitar mixtures from the existing authorized local corpus.
Each stem is an actual supplied electric guitar performance. We only crop,
shift, process and mix it; each reference event is mapped by the same shift.
No external audio, no famous song reconstruction, no generated note guesses.
Partitions preserve the original source groups, never mix train and test.
"""
from pathlib import Path
from collections import defaultdict,Counter
import json,math,struct,hashlib
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly,butter,sosfilt
ROOT=Path('/data');WORK=Path('/work');OUT=WORK/'real-two-guitars';SR=22050;SEED=42861;COUNTS={'train':40,'validation':8,'test':16};SECS=14.

def read(row):
    p=ROOT/row['audio'];x,sr=sf.read(p,dtype='float32',always_2d=True);x=x.mean(1)
    if sr!=SR:
        g=math.gcd(sr,SR);x=resample_poly(x,SR//g,sr//g).astype(np.float32)
    r=json.loads((ROOT/row['reference']).read_text(encoding='utf-8-sig'));notes=[n for n in r['notes'] if 0<=n['start']<n['end'] and 0<=int(n['pitch'])<128];return x,notes

def choose_sources(rows):
    groups={}
    for r in rows:
        if r.get('instrument')!='electric':continue
        # Prefer unshifted real recordings; shifted grid variants belong to the same group.
        a=r['audio'];score=2 if 'music-precision' in a else 1 if a.endswith('-0.wav') or not a.startswith('grid/') else 0;k=r['group']
        if k not in groups or score>groups[k][0]:groups[k]=(score,r)
    out=[]
    for k,(_,r) in groups.items():
        x,n=read(r)
        if len(x)<8*SR or len(n)<8:continue
        hist=np.bincount([int(a['pitch'])%12 for a in n],minlength=12).astype(float);hist/=max(1,hist.sum());ts=np.sort(np.unique(np.round([a['start'] for a in n],2)));ioi=np.diff(ts);ioi=ioi[(ioi>.045)&(ioi<1.)];spacing=float(np.median(ioi)) if len(ioi) else .25
        out.append(dict(row=r,x=x,notes=n,chroma=hist,spacing=spacing))
    return out

def compatible(a,b):
    h=float(np.dot(a['chroma'],b['chroma'])/(np.linalg.norm(a['chroma'])*np.linalg.norm(b['chroma'])+1e-8));d=abs(np.log2(a['spacing']/b['spacing']));return h-.15*min(d,2)

def crop(src,rng,length,offset,profile):
    x=src['x'];notes=src['notes'];N=round(length*SR);shift=round(offset*SR);available=max(1,len(x)-N+shift);start=int(rng.integers(0,available)) if available>1 else 0
    # Start near the next genuine attack, with a small lead-in. Preserve prior
    # ringing at the edge but mark boundary attacks separately in the reference.
    candidates=[n['start'] for n in notes if start/SR<=n['start']<start/SR+.7]
    if candidates:start=max(0,round((min(candidates)-.12)*SR))
    seg=np.zeros(N,np.float32);take=min(N-shift,len(x)-start);take=max(0,take);seg[shift:shift+take]=x[start:start+take]
    # Tone variation: real electric audio, gentle EQ, optional saturation.
    seg=seg/max(1e-6,float(np.sqrt(np.mean(seg*seg))))*.11
    if profile!='clean':
        lo=float(rng.uniform(45,115));hi=float(rng.uniform(3900,8500));sos=butter(2,[lo,hi],btype='bandpass',fs=SR,output='sos');seg=sosfilt(sos,seg).astype(np.float32)
    if profile=='drive':seg=np.tanh(seg*float(rng.uniform(3,8))).astype(np.float32)
    elif profile=='crunch':seg=np.tanh(seg*float(rng.uniform(1.3,3))).astype(np.float32)
    seg=seg/max(1e-6,float(np.sqrt(np.mean(seg*seg))))*.13
    fade=min(100,take//2)
    if fade>0:seg[shift:shift+fade]*=np.linspace(0,1,fade);seg[shift+take-fade:shift+take]*=np.linspace(1,0,fade)
    mapped=[]
    for n in notes:
        a=float(n['start'])-start/SR+shift/SR;b=float(n['end'])-start/SR+shift/SR
        if b<=shift/SR or a>=min(length,(shift+take)/SR):continue
        # Include clipped sustain as an active note; it is not a new attack.
        z={k:v for k,v in n.items() if k not in ('start','end','track')};z.update(start=max(shift/SR,a),end=min(length,(shift+take)/SR,b),attack_observed=a>=shift/SR,end_observed=b<=(shift+take)/SR)
        if z['end']>z['start']:mapped.append(z)
    return seg,mapped,{'crop_sample':start,'offset_sample':shift,'profile':profile,'source':src['row']['audio'],'reference':src['row']['reference'],'group':src['row']['group']}

def varlen(n):
    n=int(n);b=[n&127];n>>=7
    while n:b.append((n&127)|128);n>>=7
    return bytes(b[::-1])

def midi_track(notes,channel,name):
    events=[]
    for n in notes:
        if not n['attack_observed']:continue
        a=round(n['start']*1920);b=max(a+1,round(n['end']*1920));p=int(n['pitch']);events.extend([(a,1,bytes([0x90|channel,p,88])),(b,0,bytes([0x80|channel,p,0]))])
    z=bytearray(b'\x00\xff\x03'+varlen(len(name))+name.encode());z+=bytes([0,0xC0|channel,30]);last=0
    for t,_,v in sorted(events,key=lambda x:(x[0],x[1])):z+=varlen(t-last)+v;last=t
    z+=b'\x00\xff\x2f\x00';return b'MTrk'+struct.pack('>I',len(z))+z

def write_midi(path,tracks):
    tempo=b'\x00\xff\x51\x03\x07\xa1\x20\x00\xff\x2f\x00';z=b'MThd'+struct.pack('>IHHH',6,1,3,960)+b'MTrk'+struct.pack('>I',len(tempo))+tempo
    for i,ns in enumerate(tracks):z+=midi_track(ns,i,f'Guitar {i+1}')
    path.write_bytes(z)

def write_case(path,src,rng,idx,split):
    length=min(SECS,min(len(s['x'])/SR for s in src));length=math.floor(length*4)/4;N=round(length*SR);tone=('clean','crunch','drive','drive');profiles=[tone[idx%4],tone[(idx+2)%4]];offset=[.10,float(rng.choice([.10,.14,.20,.30]))];pan=[float(rng.uniform(-.95,-.2)),float(rng.uniform(.2,.95))] if idx%4 else [0.,0.];gain=[1.,float(rng.uniform(.55,1.25))];waves=[];tracks=[];spec=[]
    for i,s in enumerate(src):
        x,n,m=crop(s,rng,length,offset[i],profiles[i]);x=x[:,None]*np.sqrt(np.array([(1-pan[i])/2,(1+pan[i])/2],np.float32))[None,:]*gain[i];waves.append(x);tracks.append(n);m.update(pan=pan[i],gain=gain[i]);spec.append(m)
    assert all(len([n for n in ns if n['attack_observed']])>=5 for ns in tracks)
    peak=max(float(np.max(np.abs(waves[0]+waves[1]))),*[float(np.max(np.abs(x))) for x in waves]);scale=min(1.,.94/max(1e-6,peak));waves=[v*scale for v in waves]
    path.mkdir(parents=True,exist_ok=True)
    # Quantize each real stem once; sum its integer samples, so the mixture
    # equals the two saved stems exactly (to at most one LSB).
    pcm=[np.rint(x*32767).astype(np.int16) for x in waves];mix=(pcm[0].astype(np.int32)+pcm[1].astype(np.int32));assert np.max(np.abs(mix))<=32767
    for f,x in [('guitar1.wav',pcm[0]),('guitar2.wav',pcm[1]),('mix.wav',mix.astype(np.int16))]:sf.write(path/f,x,SR,subtype='PCM_16')
    data={'sample_rate':SR,'duration':N/SR,'split':split,'tracks':[{'name':f'Guitar {i+1}','notes':ns,'source':m} for i,(ns,m) in enumerate(zip(tracks,spec))],'evaluation':{'ignore_start_seconds':.25,'ignore_end_seconds':.10,'boundary_sustain':'exclude attack_observed=false'}}
    (path/'reference.json').write_text(json.dumps(data,indent=2));write_midi(path/'reference.mid',tracks)
    # Verify disk samples and exact annotation ranges, not just construction.
    a=sf.read(path/'guitar1.wav',dtype='int16')[0].astype(np.int32);b=sf.read(path/'guitar2.wav',dtype='int16')[0].astype(np.int32);c=sf.read(path/'mix.wav',dtype='int16')[0].astype(np.int32);assert np.array_equal(a+b,c)
    assert all(0<=n['start']<n['end']<=length+1e-6 for ns in tracks for n in ns)
    return {'path':str(path.relative_to(OUT)),'groups':[m['group'] for m in spec],'duration':length,'notes':[sum(n['attack_observed'] for n in ns) for ns in tracks],'mixture_sha256':hashlib.sha256((path/'mix.wav').read_bytes()).hexdigest()}

def main():
    rng=np.random.default_rng(SEED);OUT.mkdir(exist_ok=True);manifest=json.loads((WORK/'manifest.json').read_text());result={};groups={}
    for split,count in COUNTS.items():
        sources=choose_sources(manifest[split]);groups[split]={x['row']['group'] for x in sources};assert len(sources)>=2
        pairs=[(i,j,compatible(a,b)) for i,a in enumerate(sources) for j,b in enumerate(sources) if i<j];scores=np.array([p[2] for p in pairs]);weights=np.exp((scores-scores.max())*3);weights/=weights.sum();results=[]
        # Rotate the first source to guarantee broad source coverage.
        for idx in range(count):
            i=idx%len(sources);options=[p for p in pairs if i in p[:2]];w=np.exp(np.array([p[2] for p in options])*3);w/=w.sum();a,b,_=options[int(rng.choice(len(options),p=w))];src=[sources[a],sources[b]]
            if idx%2:src.reverse()
            for k in range(8):
                try:r=write_case(OUT/split/f'{idx:03d}',src,rng,idx,split);break
                except AssertionError:
                    if k==7:raise
            results.append(r)
        result[split]=results;print(split,'examples',len(results),'seconds',round(sum(r['duration'] for r in results),1),'guitar attacks',sum(sum(r['notes']) for r in results),flush=True)
    assert not(groups['train']&groups['validation'] or groups['train']&groups['test'] or groups['validation']&groups['test'])
    (OUT/'manifest.json').write_text(json.dumps({'seed':SEED,'source_groups':{k:sorted(v) for k,v in groups.items()},'splits':result},indent=2));print('verified all mixtures sample-exact; source groups disjoint',flush=True)
if __name__=='__main__':main()
