import {soloPass} from '../frontend/src/soloPass.ts';
import {readFileSync,readdirSync} from 'node:fs';
import assert from 'node:assert/strict';
const root = '.lab/music-precision';
const read = file => JSON.parse(readFileSync(root+'/'+file,'utf8').replace(/^\uFEFF/,''));
const tuning = [64,59,55,50,45,40];
const pitch = n => tuning[n.string-1]+n.fret;
for (const set of ['holdout','ms-independent','confirmation','development']) {
  let total=0,omitted=0,moved=0,clips=0;
  for (const f of readdirSync(root+'/'+set).filter(f=>f.endsWith('.reference.json'))) {
    const data=read(set+'/'+f);
    const res=soloPass({...data,fingering:{instrument:data.instrument,tuning}});
    total+=data.notes.length;
    omitted+=data.notes.length-res.draft.notes.length;
    moved+=res.phrases.reduce((v,s)=>v+s.moved,0);
    clips++;
  }
  console.log(set,{clips,total,omitted,moved});
}
// Replay captured Dettato + TabCNN scores at double tempo. This only tests
// the postprocessor, it does not rerun inference on faster audio.
for (const interval of [4,7,12]) {
  const song=read('players/inputs/parallel'+interval+'-mix.score.json');
  const fast={...song,notes:song.notes.map(n=>({...n,start:n.start/2,end:n.end/2}))};
  for (const [i,voice] of ['lower','upper'].entries()) {
    const ref=read('players/parallel'+interval+'-'+i+'.json').notes;
    const pass=soloPass(fast,voice);
    const report=d=>{
      const used=new Set();
      for (const n of ref) {
        const match=d.notes.find(v=>!used.has(v)&&pitch(v)===n.pitch&&Math.abs(v.start*2-n.start)<=.05);
        if (match) used.add(match);
      }
      return [used.size,d.notes.length,ref.length,(200*used.size/(d.notes.length+ref.length)).toFixed(2)];
    };
    assert(pass.draft.notes.every(n=>fast.notes.some(v=>v.start===n.start&&pitch(n)===pitch(v))));
    console.log(interval,voice,report(fast),report(pass.draft));
  }
}
