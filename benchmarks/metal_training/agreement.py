"""Conservative agreement between independently trained pitch detectors."""
import json,sys
from pathlib import Path
import numpy as np
ROOT=Path.cwd();sys.path.insert(0,str(ROOT));from benchmarks.compare_gp import pair
DIR=ROOT/'.lab/metal-detector'

def combine(a,b,p,q):
    n=max(p.shape[1],q.shape[1]);p=np.pad(p,((0,0),(0,n-p.shape[1]),(0,0)));q=np.pad(q,((0,0),(0,n-q.shape[1]),(0,0)));prob=np.maximum(p,q).astype(np.float16)
    notes=[]
    for i,j in pair(a,b,.055):
        x,y=a[i],b[j];start=(x['start']+y['start'])/2;end=max(start+.015,(x['end']+y['end'])/2);notes.append({'pitch':x['pitch'],'start':start,'end':end,'confidence':min(x.get('confidence',0),y.get('confidence',0))})
    return sorted(notes,key=lambda x:x['start']),prob

def main():
    for split in ('validation','test'):
        a=json.loads((DIR/(split+'-predictions.json')).read_text());b={r['tag']:r for r in json.loads((DIR/('transfer-'+split+'-predictions.json')).read_text())};out=[]
        for r in a:
            tag=r['tag'];notes,p=combine(r['notes'],b[tag]['notes'],np.load(DIR/(tag+'-prob.npy')),np.load(DIR/('transfer-'+tag+'-prob.npy')));np.save(DIR/('agreement-'+tag+'-prob.npy'),p);out.append({**r,'notes':notes})
        (DIR/('agreement-'+split+'-predictions.json')).write_text(json.dumps(out))
    if (DIR/'transfer-metal-predictions.json').is_file():
        a=json.loads((DIR/'metal-predictions.json').read_text());b=json.loads((DIR/'transfer-metal-predictions.json').read_text());out={}
        for name,notes in a.items():
            v,p=combine(notes,b[name],np.load(DIR/(name+'-prob.npy')),np.load(DIR/('transfer-'+name+'-prob.npy')));np.save(DIR/('agreement-'+name+'-prob.npy'),p);out[name]=v
        (DIR/'agreement-metal-predictions.json').write_text(json.dumps(out))
if __name__=='__main__':main()
