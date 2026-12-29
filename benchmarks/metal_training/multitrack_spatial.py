"""Evaluate robust stereo direction consensus on exact local two-guitar pairs.
Estimation uses only the mixture. Ground-truth stems are read for aggregate
SI-SDR after estimation; mono/ambiguous inputs must remain unsplit.
"""
import json,sys
from pathlib import Path
import numpy as np
import soundfile as sf
from scipy.signal import stft,find_peaks
from scipy.ndimage import gaussian_filter1d
from riffly.spatial import directions
D=Path('/work/real-two-guitars');OUT=D/'spatial-metrics.json';BINS=np.linspace(-1.005,1.005,202);CENTERS=(BINS[:-1]+BINS[1:])/2

def old(x,sr):
    votes=[];active=0
    for a in range(0,len(x),sr*10):
        block=x[a:a+sr*10]
        if len(block)<2048 or np.std(block)<1e-5:continue
        active+=1;p=directions(block)
        if len(p)==2 and p[1]-p[0]>=.2:votes.append(p)
    if not votes:return None
    c=np.median(votes,axis=0);stable=np.max(abs(np.array(votes)-c),axis=1)<=.075
    return c if stable.sum()>=.6*active else None

def histograms(x,sr):
    result=[]
    # Reject almost rank-one mixes, including centered or duplicated mono.
    cov=x.T@x/max(1,len(x));eig=np.linalg.eigvalsh(cov)
    if eig[0]/max(eig[-1],1e-12)<.004:return None
    for a in range(0,len(x),sr*2):
        block=x[a:a+sr*2]
        if len(block)<2048 or np.std(block)<1e-5:continue
        l,r=stft(block.T,nperseg=2048,noverlap=1536)[2];sum_=l+r;mag=np.abs(sum_);ratio=(r-l)/(sum_+1e-12);floor=max(1e-7,float(np.quantile(mag,.70)));mask=(np.abs(ratio.imag)<.075)&(np.abs(ratio.real)<=1.005)&(mag>=floor)
        h=np.histogram(ratio.real[mask],bins=BINS,weights=np.sqrt(mag[mask]))[0].astype(float);mass=h.sum()
        if mass:result.append(h/mass)
    return np.array(result) if result else None

def robust(h,policy):
    share,concentration,blocks=policy
    if h is None or len(h)<2:return None
    pooled=h.mean(0);smooth=gaussian_filter1d(pooled,1.2);peaks=find_peaks(np.pad(smooth,(1,1)),distance=18,prominence=.045*max(smooth))[0]-1;peaks=peaks[(peaks>=0)&(peaks<len(CENTERS))]
    if len(peaks)<2:return None
    # Select only two separated peak regions with independent repeated support.
    pairs=[]
    for i in peaks:
        for j in peaks:
            if j-i<20:continue
            masks=[np.abs(CENTERS-CENTERS[q])<=.045 for q in (i,j)];mass=np.array([pooled[m].sum() for m in masks]);support=np.array([h[:,m].sum(1) for m in masks]);joint=(support[0]>=share*.75)&(support[1]>=share*.75)
            if mass.min()<share or mass.sum()<concentration or np.min((support>=share*.75).mean(1))<blocks or joint.mean()<.20:continue
            # A third similarly strong peak signals ambiguity rather than a
            # pair of persistent linearly mixed sources.
            if any(k not in (i,j) and min(abs(k-i),abs(k-j))>12 and smooth[k]>.7*min(smooth[i],smooth[j]) for k in peaks):continue
            # A third narrow, persistent direction with substantial independent
            # mass is incompatible with a two-source hypothesis, even if quieter.
            more=find_peaks(np.pad(smooth,(1,1)),distance=12,prominence=.015*max(smooth))[0]-1
            third=False
            for k in more:
                if not 0<=k<len(CENTERS) or min(abs(k-i),abs(k-j))<=12:continue
                mm=np.abs(CENTERS-CENTERS[k])<=.045
                if pooled[mm].sum()>=.10 and (h[:,mm].sum(1)>=.025).mean()>=.60:third=True;break
            if third:continue
            centers=np.array([np.sum(CENTERS[m]*pooled[m])/max(1e-12,pooled[m].sum()) for m in masks]);pairs.append((mass.sum()*joint.mean(),centers))
    return max(pairs,key=lambda k:k[0])[1] if pairs else None

def sisdr(a,b):
    a=a-a.mean();b=b-b.mean();proj=(a@b)/(b@b+1e-10)*b;return 10*np.log10((proj@proj+1e-9)/((a-proj)@(a-proj)+1e-9))

def metric(row,c):
    x=row['x'];s=row['src'];base=np.mean(x,axis=1);baseline=float(np.mean([sisdr(base,z) for z in s]));out=np.linalg.solve(np.stack([1-c,1+c]),x.T) if c is not None else np.stack([base,base]);a=(sisdr(out[0],s[0])+sisdr(out[1],s[1]))/2;b=(sisdr(out[0],s[1])+sisdr(out[1],s[0]))/2;return {'sisdr':float(max(a,b)),'baseline':baseline,'accepted':c is not None,'centered':row['centered']}

def load(split,m):
    rows=[]
    for r in m['splits'][split]:
        p=D/r['path'];x,sr=sf.read(p/'mix.wav',dtype='float32');a,b=[sf.read(p/f'guitar{i}.wav',dtype='float32')[0].mean(1) for i in (1,2)];z=json.loads((p/'reference.json').read_text());centered=all(t['source']['pan']==0 for t in z['tracks']);rows.append(dict(x=x,src=[a,b],hist=histograms(x,sr),old=old(x,sr),centered=centered,name=r['path']))
    return rows

def summarize(rows,z):
    return {'accepted':sum(r['accepted'] for r in z),'centered_false_accept':sum(r['accepted'] and r['centered'] for r in z),'total':len(z),'sisdr':float(np.mean([r['sisdr'] for r in z])),'baseline':float(np.mean([r['baseline'] for r in z])),'accepted_gain':float(np.mean([r['sisdr']-r['baseline'] for r in z if r['accepted']])) if any(r['accepted'] for r in z) else 0.}

def main():
    m=json.loads((D/'manifest.json').read_text());train=load('train',m);val=load('validation',m);rank=[]
    for s in (.05,.075,.10,.13):
        for c in (.35,.45,.55,.65):
            for b in (.30,.45,.60):
                th=(s,c,b);z=[metric(r,robust(r['hist'],th)) for r in train];q=summarize(train,z)
                if q['centered_false_accept']:continue
                rank.append((q['sisdr'],th))
    # Use validation to confirm a policy without touching the test mixtures.
    score,th=max(rank,key=lambda z:z[0]);v=summarize(val,[metric(r,robust(r['hist'],th)) for r in val]);print('spatial frozen',th,'train',round(score,2),'validation',v,flush=True)
    test=load('test',m);oldz=[metric(r,r['old']) for r in test];newz=[metric(r,robust(r['hist'],th)) for r in test];result={'policy':th,'validation':v,'test_existing':summarize(test,oldz),'test_robust':summarize(test,newz),'cases':[{'name':r['name'],'existing':a,'robust':b} for r,a,b in zip(test,oldz,newz)]};OUT.write_text(json.dumps(result,indent=2));print('SPATIAL TEST',result['test_existing'],result['test_robust'],flush=True)
if __name__=='__main__':main()
