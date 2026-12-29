"""Run the production guitar separator on a fixed subset of local mixtures.

Selection is stratified by source type and interference and frozen by index,
never by transcription metrics. No server job, no network, no user job changes.
"""
from pathlib import Path
import json,time,collections
import numpy as np
from riffly.isolation_engine import load_engine,run_engine
from pitchnet import WORK

D=WORK/'expanded-pairs-v2'
COUNTS={'train':12,'validation':6,'test':10}

def select(rows,n):
    # Maximize recording-group coverage; balance original instrument and
    # condition, breaking ties by fixed manifest order.
    result=[];seen=set();bucket=collections.Counter()
    while len(result)<n:
        i=max((i for i in range(len(rows)) if i not in result),key=lambda i:(-bucket[(rows[i]['kind'],rows[i]['condition'])],len(set(rows[i]['groups'])-seen),-i))
        result.append(i);seen.update(rows[i]['groups']);bucket[(rows[i]['kind'],rows[i]['condition'])]+=1
    return sorted(result)

def main():
    m=json.loads((D/'manifest.json').read_text())
    selected={s:select(m['splits'][s],n) for s,n in COUNTS.items()}
    (D/'isolation-selection.json').write_text(json.dumps(selected,indent=2))
    engine=load_engine('bs-roformer-6s',Path('/app/models'),'cuda',3)
    for split,ids in selected.items():
        for i in ids:
            row=m['splits'][split][i]
            folder=D/row['path'];out=folder/'isolated'
            if (out/'guitar.wav').is_file():continue
            t=time.monotonic()
            run_engine(engine,folder/'mix.wav',out,('guitar',),lambda *_:None)
            assert (out/'guitar.wav').is_file()
            print('production isolation',split,i,round(time.monotonic()-t,1),flush=True)

if __name__=='__main__':main()
