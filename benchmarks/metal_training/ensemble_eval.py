"""Freeze an optional detector-vote policy on validation only, then evaluate held-out data."""
import sys,json, numpy as np
from collections import defaultdict
from pathlib import Path
from bisect import bisect_left,bisect_right
ROOT=Path.cwd();sys.path.insert(0,str(ROOT));from benchmarks.compare_gp import pair
DIR=ROOT/'.lab/metal-detector';DATA=ROOT/'.lab';LOW=28;HIGH=91;STEP=220/22050

def metrics(ref,notes):
 h=len(list(pair(ref,notes,.05)));return (h,len(ref),len(notes))

def base_file(meta):
 p=DATA/meta['audio']; stem=p.with_suffix(''); fs=[stem.with_suffix('.dettato.json'),stem.with_suffix('.raw.json'),stem.with_suffix('.dettato-raw.json')];f=next((x for x in fs if x.is_file()),None)
 if f is None:return None
 d=json.loads(f.read_bytes());return d.get('notes',[]) if isinstance(d,dict) else d

def load(split,prefix=""):
 rows=[]
 for x in json.loads((DIR/(prefix+split+'-predictions.json')).read_text()):
  meta=x['meta'];base=base_file(meta)
  if base is None:continue
  ref=json.loads((DATA/meta['reference']).read_bytes())['notes'];prob=np.load(DIR/(prefix+x['tag']+'-prob.npy')).astype(np.float32);rows.append((meta,ref,base,x['notes'],prob))
 return rows

def support(prob,n):
 p=n['pitch']-LOW
 if not 0<=p<=HIGH-LOW:return 0.,0.
 i=round(n['start']/STEP);a=max(0,i-5);b=min(prob.shape[1],i+6);c=min(prob.shape[1],i+13)
 if a>=b:return 0.,0.
 return float(prob[0,a:b,p].max()),float(prob[1,max(0,i-2):c,p].max(initial=0))

def fuse(base,new,prob,policy):
 prune,add,retime,octave=policy;by=defaultdict(list);new_by=defaultdict(list)
 for n in base:by[n['pitch']].append(n['start'])
 for v in by.values():v.sort()
 for n in new:new_by[n['pitch']].append(n)
 def exists(p,t,w=.06):
  arr=by[p];return bisect_right(arr,t+w)>bisect_left(arr,t-w)
 result=[]
 for n in base:
  o,f=support(prob,n);event=dict(n)
  if prune and o<prune and f<prune and LOW<=n['pitch']<=HIGH:continue
  if octave and o<.18 and f<.30:
   for off in (-12,12):
    p=n['pitch']+off
    if not LOW<=p<=HIGH or exists(p,n['start']):continue
    alt_o,alt_f=support(prob,{**n,'pitch':p})
    if alt_o>=octave and alt_f>=.65:
     event={**n,'pitch':p,'position_hint':None,'eb_hint':None,'d_hint':None};by[p].append(n['start']);by[p].sort();break
  if retime:
   near=[a for a in new_by[event['pitch']] if abs(a['start']-n['start'])<=.04 and a.get('confidence',0)>=.8]
   if near:
    q=min(near,key=lambda a:abs(a['start']-n['start']));event['start']=(event['start']+q['start'])/2;event['end']=max(event['start']+.01,event['end'])
  result.append(event)
 if add<=1:
  for n in sorted(new,key=lambda a:-a.get('confidence',0)):
   o,f=support(prob,n)
   if n.get('confidence',0)<add or f<.55 or n['end']-n['start']<.06 or exists(n['pitch'],n['start'],.07):continue
   result.append(n);by[n['pitch']].append(n['start']);by[n['pitch']].sort()
 return sorted(result,key=lambda n:n['start'])

def aggregate(rows,fn):
 out=defaultdict(lambda:[0,0,0])
 for meta,ref,base,new,prob in rows:
  sel=fn(base,new,prob);m=metrics(ref,sel)
  keys=['all',meta.get('instrument','unknown')]
  if meta['reference'].startswith(('music-precision/holdout/','music-precision/confirmation/')):keys+=['primary']
  for key in keys:
   for i,x in enumerate(m):out[key][i]+=x
 return {k:{'hits':v[0],'reference':v[1],'predicted':v[2],'f1':2*v[0]/max(1,v[1]+v[2])} for k,v in out.items()}

def main():
 import argparse
 ap=argparse.ArgumentParser();ap.add_argument("--prefix",default="");args=ap.parse_args();prefix=args.prefix
 val=load('validation',prefix);b=aggregate(val,lambda base,new,p:base);print('baseline validation',b,flush=True)
 ranked=[]
 # Choose the policy using validation only, protecting baseline hits in both domains.
 for prune in (0,.05,.10,.18,.25):
  for add in (.65,.75,.85,.95,1.1):
   for retime in (False,True):
    for octave in (0,.92):
     policy=(prune,add,retime,octave);m=aggregate(val,lambda base,new,p:fuse(base,new,p,policy))
     if any(m[k]['hits']<.985*b[k]['hits'] for k in ('all','electric','acoustic') if k in b):continue
     score=.6*m['all']['f1']+.4*m.get('electric',m['all'])['f1'];ranked.append((score,policy,m))
 score,policy,m=max(ranked,key=lambda a:(a[0],-a[1][0],a[1][1],not a[1][2],-a[1][3]));base_score=.6*b['all']['f1']+.4*b.get('electric',b['all'])['f1']
 if score<base_score+.001:policy=(0,1.1,False,0);m=b
 frozen={'policy':policy,'validation_base':b,'validation_fused':m,'validation_standalone':aggregate(val,lambda base,new,p:new)};(DIR/(prefix+'ensemble-frozen.json')).write_text(json.dumps(frozen,indent=2));print('FROZEN',json.dumps(frozen),flush=True)
 test=load('test',prefix);r={'base':aggregate(test,lambda base,new,p:base),'standalone':aggregate(test,lambda base,new,p:new),'fused':aggregate(test,lambda base,new,p:fuse(base,new,p,policy))};(DIR/(prefix+'ensemble-test.json')).write_text(json.dumps(r,indent=2));print('HELDOUT',json.dumps(r),flush=True)
if __name__=='__main__':main()
