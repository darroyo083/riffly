/* Export and inspect the same draft with the old and current alphaTab renderers. */
const { execFileSync } = require('node:child_process');
const { readFileSync, writeFileSync, mkdirSync } = require('node:fs');
const { createRequire } = require('node:module');
const { dirname, resolve } = require('node:path');

const frontend = resolve(__dirname, '../frontend');
const dependencies = createRequire(resolve(frontend, 'package.json'));
const { buildSync } = dependencies('esbuild');
const { importer, Settings } = dependencies('@coderline/alphatab');

function renderer(text) {
  const { outputFiles } = buildSync({
    stdin: { contents: text, loader: 'ts', resolveDir: resolve(frontend, 'src') },
    bundle: true, write: false, platform: 'node', format: 'cjs', external: ['@coderline/alphatab'],
  });
  const compiled = { exports: {} };
  new Function('require', 'module', 'exports', outputFiles[0].text)(dependencies, compiled, compiled.exports);
  return compiled.exports;
}

function renderedNotes(score, bpm) {
  const notes = [];
  const staff = score.tracks[0].staves[0];
  const secondsPerTick = 60 / bpm / 960;
  const sounding = new Map();
  for (const bar of staff.bars) for (const beat of bar.voices[0].beats) {
    const start = beat.absolutePlaybackStart * secondsPerTick;
    const end = start + beat.playbackDuration * secondsPerTick;
    for (const note of beat.notes) {
      if (note.isTieDestination) {
        const held = sounding.get(note.string);
        if (held) held.end = end;
        continue;
      }
      const event = { start, end, string: staff.tuning.length + 1 - note.string, fret: note.fret, pitch: note.realValue };
      sounding.set(note.string, event);
      notes.push(event);
    }
  }
  return notes;
}

function write(renderer, input, output, duration, title) {
  const draft = JSON.parse(readFileSync(input, 'utf8'));
  const score = renderer.parseScore(draft, 'guitar', duration, title);
  const gp = renderer.exportScore(score, 'gp');
  const midi = renderer.exportScore(score, 'mid');
  const recovered = importer.ScoreLoader.loadScoreFromBytes(gp, new Settings());
  const rendered = renderedNotes(score, draft.bpm);
  const roundTrip = renderedNotes(recovered, draft.bpm);
  if (rendered.length !== roundTrip.length || rendered.some((note, index) => {
    const saved = roundTrip[index];
    return note.pitch !== saved.pitch || note.string !== saved.string || note.fret !== saved.fret;
  }) || !Buffer.from(midi).subarray(0, 4).equals(Buffer.from('MThd'))) {
    throw new Error(`Exportación inválida para ${title}`);
  }
  writeFileSync(`${output}.gp`, gp);
  writeFileSync(`${output}.mid`, midi);
  writeFileSync(`${output}.rendered.json`, JSON.stringify(rendered));
  writeFileSync(`${output}.alphatex`, renderer.toAlphaTex(draft, 'guitar', duration));
  console.log(title, JSON.stringify({ draft: draft.notes.length, rendered: rendered.length, gp7: roundTrip.length }));
}

const [baseline, oldFile, newFile, output, seconds] = process.argv.slice(2);
if (!seconds) throw new Error('Uso: node benchmarks/export_transcription.cjs COMMIT antes.json despues.json prefijo segundos');
mkdirSync(dirname(output), { recursive: true });
const previous = renderer(execFileSync('git', ['show', `${baseline}:frontend/src/notation.ts`], { encoding: 'utf8' }));
const current = renderer(readFileSync(resolve(frontend, 'src/notation.ts'), 'utf8'));
write(previous, oldFile, `${output}-antes`, Number(seconds), 'Antes');
write(current, newFile, `${output}-despues`, Number(seconds), 'Después');
