/* Export synchronized experimental drafts through Riffly's notation code. */
const { readFileSync, writeFileSync } = require('node:fs');
const { createRequire } = require('node:module');
const { resolve } = require('node:path');
const frontend = resolve(__dirname, '../frontend');
const dependencies = createRequire(resolve(frontend, 'package.json'));
const { importer, Settings } = dependencies('@coderline/alphatab');
const { outputFiles } = dependencies('esbuild').buildSync({
  entryPoints: [resolve(frontend, 'src/notation.ts')],
  bundle: true, write: false, platform: 'node', format: 'cjs', external: ['@coderline/alphatab'],
});
const compiled = { exports: {} };
new Function('require', 'module', 'exports', outputFiles[0].text)(dependencies, compiled, compiled.exports);
const { toAlphaTex, exportScore } = compiled.exports;
const [output, duration, ...files] = process.argv.slice(2);
if (files.length < 2 || !(Number(duration) > 0)) throw new Error('Uso: salida.gp segundos pista1.json pista2.json ...');
const drafts = files.map(file => JSON.parse(readFileSync(file, 'utf8')));
const text = drafts.map((draft, index) => {
  if (draft.bpm !== drafts[0].bpm) throw new Error('Las pistas requieren un tempo común');
  const source = toAlphaTex(draft, 'guitar', Number(duration));
  return index ? source.slice(source.indexOf('\\track')) : source;
}).join('\n');
const score = importer.ScoreLoader.loadAlphaTex(text, new Settings());
score.title = 'Riffly · Separación experimental';
drafts.forEach((draft, index) => {
  const track = score.tracks[index];
  track.name = 'Guitarra ' + (index + 1);
  track.shortName = 'G' + (index + 1);
  track.playbackInfo.primaryChannel = index * 2;
  track.playbackInfo.secondaryChannel = index * 2 + 1;
});
const binary = exportScore(score, 'gp');
const recovered = importer.ScoreLoader.loadScoreFromBytes(binary, new Settings());
function events(track) {
  return track.staves[0].bars.flatMap(bar => bar.voices[0].beats.flatMap(beat =>
    beat.notes.filter(n => !n.isTieDestination).map(n => [beat.absolutePlaybackStart, n.string, n.fret])));
}
if (recovered.tracks.length !== drafts.length) throw new Error('Número incorrecto de pistas');
recovered.tracks.forEach((track, i) => {
  const notes = events(track);
  if (notes.length !== drafts[i].notes.length || JSON.stringify(notes) !== JSON.stringify(events(score.tracks[i]))) {
    throw new Error('Discrepancia en ' + track.name);
  }
  console.log(track.name, notes.length);
});
writeFileSync(output, binary);
