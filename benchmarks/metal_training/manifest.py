"""Build a fixed local manifest with recording-group isolation."""
import collections,hashlib,json,re
from pathlib import Path
import soundfile as sf
ROOT=Path('.lab'); OUT=ROOT/'metal-detector'
TRAIN_FOLDERS=('music-precision/development','grid','validation3','validation4','fingering','v3src','e6-acoustic','e26-check/single','e19-check/comp','e18-check/single','e18-check/comp','e18-check/eg')
TEST_FOLDERS=('music-precision/holdout','music-precision/confirmation','music-precision/ms-independent','gridblind','generalization-holdout')
def group(p):
 m=re.match(r'(guitarset-\d+|egset-\d+|guitar-techs-p\d+-\d+)',p.name,re.I)
 return m[1].lower() if m else p.name.removesuffix('.reference.json').lower()
def usable(p):
 w=p.with_name(p.name.removesuffix('.reference.json')+'.wav')
 if not w.is_file():return None
 try:
  ref=json.loads(p.read_bytes()); notes=ref['notes'];info=sf.info(w)
  if len(notes)<5 or not 1<=info.duration<=40 or not all('pitch' in n and 'start' in n and 'end' in n for n in notes):return None
  return {'audio':w.relative_to(ROOT).as_posix(),'reference':p.relative_to(ROOT).as_posix(),'group':group(p),'duration':info.duration,'instrument':ref.get('instrument','unknown'),'source_start':ref.get('start',None),'notes':len(notes)}
 except (ValueError,KeyError,RuntimeError,OSError):return None

def main():
 test=[]
 for folder in TEST_FOLDERS:
  for p in sorted((ROOT/folder).glob('*.reference.json')):
   x=usable(p)
   if x:test.append(x)
 reserved={r['group'] for r in test};all_train=collections.defaultdict(list);seen=set()
 for folder in TRAIN_FOLDERS:
  for p in sorted((ROOT/folder).glob('*.reference.json')):
   x=usable(p)
   if not x or x['group'] in reserved:continue
   # Recognizable dataset recording IDs only, no commercial song filenames.
   if not re.fullmatch(r'(guitarset-\d+|egset-\d+|guitar-techs-p\d+-\d+)',x['group']):continue
   digest=hashlib.sha256((ROOT/x['audio']).read_bytes()).hexdigest()
   if digest in seen:continue
   seen.add(digest);all_train[x['group']].append(x)
 groups=sorted(all_train,key=lambda s:hashlib.sha256(('metal-split-v1:'+s).encode()).hexdigest());val=set()
 for family in ('egset','guitarset','guitar-techs'):
  subset=[g for g in groups if g.startswith(family)]
  if len(subset)>=4:val.update(subset[:max(2,round(.15*len(subset)))])
 # Up to three non-identical excerpts per recording. Validation and tests stay unaugmented.
 selected=[]
 for g,items in all_train.items():
  chosen=[]
  for item in sorted(items,key=lambda q:(q['source_start'] is None, -(q['duration']),q['audio'])):
   start=item['source_start']
   if start is not None and any(x['source_start'] is not None and abs(start-x['source_start'])<min(item['duration'],x['duration'])*.45 for x in chosen):continue
   chosen.append(item)
   if len(chosen)==3:break
  selected.extend(chosen)
 train=[x for x in selected if x['group'] not in val];validation=[x for x in selected if x['group'] in val]
 assert not ({x['group'] for x in train}&{x['group'] for x in validation+test})
 assert not ({x['group'] for x in validation}&{x['group'] for x in test})
 # Independent standard test folders retained; gridblind/generalization diagnostic separate.
 manifest={'train':train,'validation':validation,'test':test,'reserved_song_eval':'multi-metal (five user-supplied recordings; not used in training or threshold selection)'}
 (OUT/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
 for key,rows in [('train',train),('validation',validation),('test',test)]:
  print(key,'clips',len(rows),'groups',len({x['group'] for x in rows}),'seconds',round(sum(x['duration'] for x in rows),1),'instrument',collections.Counter(x['instrument'] for x in rows),'notes',sum(x['notes'] for x in rows))
if __name__=='__main__':main()
