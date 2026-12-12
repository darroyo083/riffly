import { test } from 'node:test';
import assert from 'node:assert/strict';
import { soloPass } from '../frontend/src/soloPass.ts';

const tuning = [63,58,54,49,44,39];
const pitch = n => tuning[n.string-1]+n.fret;
const draft = notes => ({ notes, bpm: 132, fingering: {mode:'auto', instrument:'electric', tuning} });
const line = [5,7,9,7,5,8,7,5].map((fret,i) => ({
  start:i*.1,end:i*.1+.085,fret,string:3,bend:0,techniques:[],
}));
function pair(interval) {
  return line.flatMap(n=>[n,{...n,start:n.start+.01,end:n.end+.01,string:2,fret:n.fret+interval-4}]);
}

test('voicings keep exact source pitches and times, even under alternate tuning',()=>{
  for(const delta of [3,4,7,12]) {
    const score=draft(pair(delta));
    const before=structuredClone(score);
    for(const [voice,offset] of [['lower',0],['upper',delta]]) {
      const result=soloPass(score,voice);
      assert(result.parallel);
      assert.deepEqual(result.draft.notes.map(pitch),line.map(n=>pitch(n)+offset));
      for(const n of result.draft.notes) {
        assert(n.fret>=0 && n.fret<=24);
        assert(score.notes.some(o=>o.start===n.start && pitch(o)===pitch(n)));
      }
    }
    assert.deepEqual(score,before);
  }
});
test('preserves isolated octaves, repeating grips, slow harmonies, bass and rhythm mode',()=>{
  const octave=pair(12);
  for(const notes of [octave.slice(0,2),octave.map(n=>({...n,fret:5})),
      octave.map(n=>({...n,start:n.start*3,end:n.end*3})),line]) {
    const original=draft(notes);
    assert.deepEqual(soloPass(original).draft,original);
  }
  for(const settings of [{mode:'rhythm'},{instrument:'bass'}]) {
    const original=draft(octave);
    Object.assign(original.fingering,settings);
    assert.equal(soloPass(original).draft,original);
  }
});
test('protected techniques and overlapping arpeggios survive',()=>{
  const marked=pair(3).map(n=>({...n,techniques:['vibrato']}));
  const arpeggio=line.map((n,i)=>({...n,string:1+i%4,end:n.start+.32}));
  for(const notes of [marked,arpeggio]) assert.deepEqual(soloPass(draft(notes)).draft.notes,notes);
});
test('does not turn a single rapid repeated pitch into a chord',()=>{
  const repeats=line.map((n,i)=>({...n,start:i*.03,end:i*.03+.029,fret:9}));
  assert.deepEqual(soloPass(draft(repeats)).draft.notes,repeats);
});

test('keeps a repeated open pedal free under an upper melody',()=>{
  const notes=[0,5,0,0,8,0,0,7,0,7,0,0,10,0,8,8].map((v,i)=>({
    start:i*.1,end:i*.1+.09,string:v===0?2:1,fret:v===0?0:v-5,bend:0
  }));
  const result=soloPass(draft(notes));
  assert.deepEqual(result.draft.notes.map(n=>[n.string,n.fret]),notes.map(n=>[n.string,n.fret]));
});

test('staggered moving octaves follow one voice without deleting the original',()=>{
  const notes = pair(12).map((n,i)=>i%2 ? {...n,start:n.start+.04,end:n.end+.04} : n);
  const score=draft(notes);
  for (const [voice,delta] of [['lower',0],['upper',12]]) {
    const result=soloPass(score,voice);
    assert.deepEqual(result.draft.notes.map(pitch),line.map(n=>pitch(n)+delta));
  }
  assert.equal(score.notes.length,16);
});

test('lower practice leaves a sustained distant note to the upper part',()=>{
  const bass = [0,.09,.19].map(start=>({...line[0],start,end:start+.08,string:6,fret:2}));
  const high = {...line[0],start:.04,end:.2,string:1,fret:2};
  const score=draft([bass[0],high,...bass.slice(1)]);
  assert.deepEqual(soloPass(score,'lower').draft.notes,bass);
  assert.deepEqual(soloPass(score,'upper').draft.notes,score.notes);
  high.bend=1;
  assert.deepEqual(soloPass(score,'lower').draft.notes,score.notes);
});
