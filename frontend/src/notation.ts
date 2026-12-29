import { exporter, importer, midi, Settings, type model } from '@coderline/alphatab';
import { defaultFingering, trackNames, type Draft, type Note, type Technique, type Track } from './model';

const pitchNames = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
const effects: Record<Technique, string> = {
  slide: 'ss', legato_slide: 'sl', vibrato: 'v', hammer_on: 'h', pull_off: 'h', palm_mute: 'pm',
};
export type NotationMode = 'precise' | 'practice';
const PRACTICE_TOLERANCE = 0.035;

export function notationResolution(draft: Draft): number {
  const ordered = [...draft.notes].sort((a, b) => a.start - b.start);
  for (const resolution of [64, 128, 256]) {
    const rate = draft.bpm * resolution / 240;
    const strings = new Map<number, number>();
    let first = ordered[0]?.start ?? 0;
    let lastSlot = -1;
    const matches = ordered.every(note => {
      const slot = Math.round(note.start * rate);
      if (slot !== lastSlot) first = note.start;
      const error = Math.abs(note.start - slot / rate);
      if (error > 0.012 || note.start - first >= 0.012 || strings.get(note.string) === slot) return false;
      strings.set(note.string, slot);
      lastSlot = slot;
      return true;
    });
    if (matches) return resolution;
  }
  return 256;
}

function practiceGrid(value: number, rate: number, minimum: number, maximum: number, resolution: number) {
  for (const denominator of [8, 16, 32, 64, 128, 256]) {
    if (denominator > resolution) break;
    const step = resolution / denominator;
    const slot = Math.round(value * rate / step) * step;
    if (slot >= minimum && slot <= maximum && Math.abs(slot / rate - value) <= PRACTICE_TOLERANCE) return slot;
  }
  return Math.max(minimum, Math.min(maximum, Math.round(value * rate)));
}

export function toAlphaTex(draft: Draft, track: Track, duration: number, resolution = notationResolution(draft),
  mode: NotationMode = 'precise', sources?: Note[][]): string {
  const slotsPerBar = resolution;
  const rhythmicValues = Array.from({ length: Math.log2(resolution) + 1 }, (_, index) => resolution / 2 ** index);
  const slotsPerSecond = draft.bpm * resolution / 240;
  const total = Math.max(slotsPerBar, Math.ceil(duration * slotsPerSecond / slotsPerBar) * slotsPerBar);
  const starts = new Map<number, Note[]>();
  const ends = new Map<number, Note[]>();
  const lastOnString = new Map<number, { slot: number; index: number }>();
  const timeline: { note: Note; start: number; end: number }[] = [];
  let groupTime = Number.NEGATIVE_INFINITY;
  let groupSlot = -1;
  let previousSlot = -1;
  for (const note of [...draft.notes].sort((a, b) => a.start - b.start)) {
    const rounded = Math.round(note.start * slotsPerSecond);
    const prior = lastOnString.get(note.string);
    const separateAttack = note.start - groupTime > 0.018;
    let start = Math.min(total - 1, Math.max(rounded, (prior?.slot ?? -1) + 1));
    let end = Math.max(start + 1, Math.round(note.end * slotsPerSecond));
    if (mode === 'practice') {
      const minimum = Math.min(total - 1, Math.max(previousSlot, groupSlot + Number(separateAttack),
        (prior?.slot ?? -1) + 1));
      const maximum = Math.max(minimum, Math.min(total - 1, Math.ceil(note.end * slotsPerSecond) - 1));
      start = practiceGrid(note.start, slotsPerSecond, minimum, maximum, resolution);
      end = practiceGrid(note.end, slotsPerSecond, start + 1, total, resolution);
      if (prior) timeline[prior.index].end = Math.min(timeline[prior.index].end, start);
      if (separateAttack) {
        groupTime = note.start;
        groupSlot = start;
      }
      previousSlot = start;
    }
    lastOnString.set(note.string, { slot: start, index: timeline.length });
    timeline.push({ note, start, end });
  }
  for (const { note, start, end } of timeline) {
    starts.set(start, [...(starts.get(start) ?? []), note]);
    ends.set(end, [...(ends.get(end) ?? []), note]);
  }
  const figures = rhythmicValues.flatMap(size => mode === 'practice' && size >= 2
    ? [{ size: size * 1.5, noteValue: size, dotted: true }, { size, noteValue: size, dotted: false }]
    : [{ size, noteValue: size, dotted: false }]);
  const boundaries = new Set([0, ...starts.keys(), ...ends.keys()]);
  for (let slot = slotsPerBar; slot <= total; slot += slotsPerBar) boundaries.add(slot);
  const points = [...boundaries].sort((a, b) => a - b);
  const active = new Map<number, Note>();
  const bars: string[] = [];
  let beats: string[] = [];
  for (let index = 0; index < points.length - 1; index += 1) {
    const slot = points[index];
    for (const note of ends.get(slot) ?? []) {
      if (active.get(note.string) === note) active.delete(note.string);
    }
    const attacks = new Set<Note>();
    for (const note of starts.get(slot) ?? []) {
      if (attacks.has(active.get(note.string)!)) continue;
      active.set(note.string, note);
      attacks.add(note);
    }
    let remaining = points[index + 1] - slot;
    for (const { size, noteValue, dotted } of figures) {
      if (size > remaining) continue;
      const notes = [...active.values()].map(note => {
        if (!attacks.has(note)) return `-.${note.string}`;
        const properties = new Set((note.techniques ?? []).map(technique => effects[technique]));
        if (note.bend) properties.add(`b (0 ${2 * note.bend})`);
        return `${note.fret}.${note.string}${properties.size ? `{${[...properties].join(' ')}}` : ''}`;
      });
      const token = notes.length === 0 ? 'r' : notes.length === 1 ? notes[0] : `(${notes.join(' ')})`;
      beats.push(`:${slotsPerBar / noteValue} ${token}${dotted ? ' {d}' : ''}`);
      sources?.push([...active.values()]);
      attacks.clear();
      remaining -= size;
    }
    if (points[index + 1] % slotsPerBar === 0) {
      bars.push(beats.join(' '));
      beats = [];
    }
  }
  const settings = draft.fingering ?? defaultFingering(track);
  const tuning = settings.tuning.map(pitch => `${pitchNames[pitch % 12]}${Math.floor(pitch / 12) - 1}`).join(' ');
  const instrument = { bass: 33, acoustic: 25, electric: 27 }[settings.instrument];
  return `\\tempo ${draft.bpm} \\track "${trackNames[track]}" \\staff {tabs} \\instrument ${instrument} \\tuning (${tuning}) . ${bars.join(' | ')}`;
}

// Keep identities through quantization, chords and tied continuations.
export const sourceNotes = new WeakMap<model.Note, Note>();

export function parseScore(draft: Draft, track: Track, duration: number, title: string, mode: NotationMode = 'precise') {
  const settings = new Settings();
  const resolution = mode === 'practice' ? 256 : notationResolution(draft);
  const sources: Note[][] = [];
  const score = importer.ScoreLoader.loadAlphaTex(toAlphaTex(draft, track, duration, resolution, mode, sources), settings);
  const staff = score.tracks[0].staves[0];
  const beats = staff.bars.flatMap(bar => bar.voices[0].beats);
  if (beats.length === sources.length) beats.forEach((beat, i) => {
    for (const note of beat.notes) {
      const source = sources[i].find(n => n.string === staff.tuning.length + 1 - note.string);
      if (source && (note.isTieDestination || source.fret === note.fret)) sourceNotes.set(note, source);
    }
  });
  score.title = title;
  return score;
}

export function parseParts(parts: Draft[], duration: number, title: string) {
  const text = parts.map((part, i) => {
    const source = toAlphaTex(part, 'guitar', duration);
    return i ? source.slice(source.indexOf('\\track')) : source;
  }).join('\n');
  const score = importer.ScoreLoader.loadAlphaTex(text, new Settings());
  score.title = title;
  score.tracks.forEach((track, i) => {
    track.name = 'Guitarra ' + (i + 1);
    track.shortName = 'G' + (i + 1);
    track.playbackInfo.primaryChannel = i * 2;
    track.playbackInfo.secondaryChannel = i * 2 + 1;
  });
  return score;
}

export function exportScore(score: model.Score, format: 'gp' | 'mid') {
  if (format === 'gp') return new exporter.Gp7Exporter().export(score, new Settings());
  const file = new midi.MidiFile();
  file.format = midi.MidiFileFormat.MultiTrack;
  const handler = new midi.AlphaSynthMidiFileHandler(file, true);
  new midi.MidiFileGenerator(score, new Settings(), handler).generate();
  return file.toBinary();
}
