// Read an explicitly provided Guitar Pro/MusicXML file locally; communicate
// note events only with the benchmark process. No audio rendering or download.
const fs = require('node:fs');
const alphaTab = require('../frontend/node_modules/@coderline/alphatab');
const [filename, ...selection] = process.argv.slice(2);
if (!filename) throw new Error('Provide a local GP/GPX/MusicXML file.');
const score = alphaTab.importer.ScoreLoader.loadScoreFromBytes(new Uint8Array(fs.readFileSync(filename)), new alphaTab.Settings());
if (score.masterBars.some(b => b.isRepeatStart || b.repeatCount > 0 || b.alternateEndings)) {
  throw new Error('Reference has repeat/alternate endings; export an unfolded score before using this benchmark.');
}
const requested = new Set(selection.map(Number));
const tracks = score.tracks.filter(t => requested.size ? requested.has(t.index) : t.playbackInfo.program >= 24 && t.playbackInfo.program <= 31);
if (!tracks.length) throw new Error('No matching guitar tracks. Select explicitly with --track.');
const changes = new Map([[0, score.tempo]]);
for (const bar of score.masterBars) {
  for (const automation of bar.tempoAutomations) {
    if (!(automation.value > 0)) throw new Error('Invalid tempo automation.');
    changes.set(bar.start + Math.round(bar.calculateDuration() * automation.ratioPosition), automation.value);
  }
}
const tempo = [...changes.entries()].sort((a,b) => a[0]-b[0]);
function seconds(tick) {
  let time = 0;
  for (let i=0; i<tempo.length; i++) {
    const [start,bpm] = tempo[i];
    if (tick <= start) break;
    time += (Math.min(tick,tempo[i+1]?.[0] ?? tick)-start)*60/(960*bpm);
  }
  return time;
}
const notes = [], stats = [];
for (const track of tracks) {
  const attacks = [];
  for (const staff of track.staves) {
    if (staff.isPercussion || !staff.tuning.length) continue;
    for (const bar of staff.bars) for (const voice of bar.voices) for (const beat of voice.beats) for (const note of beat.notes) {
      if (note.isTieDestination || note.isDead || note.string < 1 || note.fret < 0 || beat.absolutePlaybackStart < 0) continue;
      const start = seconds(beat.absolutePlaybackStart);
      let finish = beat.absolutePlaybackStart + beat.playbackDuration;
      let next = note.tieDestination, guard = 0;
      while (next && guard++ < 1000) {
        finish = Math.max(finish, next.beat.absolutePlaybackStart + next.beat.playbackDuration);
        next = next.tieDestination;
      }
      if (guard >= 1000) throw new Error('Invalid tie chain in reference.');
      const end = seconds(finish);
      if (!(end > start) || note.realValue < 0 || note.realValue > 127) continue;
      attacks.push({pitch:note.realValue,start,end,string:staff.tuning.length+1-note.string,fret:note.fret,track:track.index});
    }
  }
  notes.push(...attacks);
  stats.push({index:track.index,name:track.name,tuning:track.staves.map(s=>s.tuning),attacks:attacks.length});
}
const last = score.masterBars.at(-1);
if (!last || !notes.length) throw new Error('Reference has no playable attacks.');
process.stdout.write(JSON.stringify({tracks:stats,notes,duration:seconds(last.start+last.calculateDuration()),tempoChanges:tempo.length}));
