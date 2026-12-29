"""Compare already-frozen real-domain candidates on one prealigned local pair."""
import json
from pathlib import Path
import numpy as np
from pitchnet import WORK
from multitrack_event_verifier import load_row,metric
from multitrack_real_conservative import CACHE,matrix,modify
from multitrack_real_onset import adjust
from multitrack_real_pitch_exchange import pairs,exchange
from expanded_capture import pair

P=WORK/'expanded/prospective'

def score(m,x,probability=True):
    if 'coef' in m:
        z=((x-np.asarray(m['mean']))/np.asarray(m['scale']))@np.asarray(m['coef'])+float(m['bias'])
    else:
        z=np.full(len(x),float(m['bias']),np.float64)
        for tree in m['trees']:
            nodes=np.asarray(tree);idx=np.zeros(len(x),np.int32)
            while True:
                active=nodes[idx,5]==0
                if not np.any(active):break
                k=np.flatnonzero(active);n=nodes[idx[k]];v=x[k,n[:,1].astype(int)]
                left=np.where(np.isnan(v),n[:,6].astype(bool),v<=n[:,2])
                idx[k]=np.where(left,n[:,3],n[:,4]).astype(int)
            z+=nodes[idx,0]
    return 1/(1+np.exp(-np.clip(z,-35,35))) if probability else z

def metrics(row,notes):
    odd=[n for n in row['ref'] if n['pitch']%2==1]
    pred=[n for n in notes if n['pitch']%2==1]
    return {'f1':metric(row,notes)['f1'],'odd_f1':2*len(pair(odd,pred,.05))/max(1,len(odd)+len(pred)), 'f1_25ms':2*len(pair(row['ref'],notes,.025))/max(1,len(row['ref'])+len(notes))}

def main():
    row=load_row(P/'event-candidates.json');row['extra']=np.load(P/'event-extra.npy')
    result={'stable':metrics(row,row['raw']),'baseline':metrics(row,row['base'])}
    for typ in ('real-conservative','real-onset-regression','real-pitch-exchange','real-partial-labels'):
        directory=CACHE.parent/typ
        if not (directory/'model.json').exists() or not (directory/'frozen.json').exists():continue
        model=json.loads((directory/'model.json').read_text());cfg=json.loads((directory/'frozen.json').read_text())
        view=cfg.get('view','stem')
        if typ=='real-onset-regression':notes=adjust(row,score(model,matrix(row,view),False),*cfg['policy'])
        elif typ=='real-pitch-exchange':
            row[view]=pairs(row,view);notes=exchange(row,score(model,row[view][0]),view,cfg['threshold'])[0]
        else:notes=modify(row,score(model,matrix(row,view)),cfg['prune'],cfg['add'])
        result[typ]=metrics(row,notes)
    (P/'frozen-event-results.json').write_text(json.dumps(result,indent=2))
    print({k:{a:round(v*100,3) for a,v in z.items()} for k,z in result.items()},flush=True)

if __name__=='__main__':main()
