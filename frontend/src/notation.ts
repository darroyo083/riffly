import { exporter, importer, midi, Settings, type model } from '@coderline/alphatab';
import { defaultFingering, trackNames, type Draft, type Note, type Technique, type Track } from './model';

const pitchNames = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
const effects: Record<Technique, string> = {
  slide: 'ss', legato_slide: 'sl', vibrato: 'v', hammer_on: 'h', pull_off: 'h', palm_mute: 'pm',
};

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

export function toAlphaTex(draft: Draft, track: Track, duration: number, resolution = notationResolution(draft)): string {
  const slotsPerBar = resolution;
  const rhythmicValues = Array.from({ length: Math.log2(resolution) + 1 }, (_, index) => resolution / 2 ** index);
  const slotsPerSecond = draft.bpm * resolution / 240;
  const total = Math.max(slotsPerBar, Math.ceil(duration * slotsPerSecond / slotsPerBar) * slotsPerBar);
  const starts = new Map<number, Note[]>();
  const ends = new Map<number, Note[]>();
  const lastOnString = new Map<number, number>();
  for (const note of [...draft.notes].sort((a, b) => a.start - b.start)) {
    const rounded = Math.round(note.start * slotsPerSecond);
    const start = Math.min(total - 1, Math.max(rounded, (lastOnString.get(note.string) ?? -1) + 1));
    lastOnString.set(note.string, start);
    const end = Math.max(start + 1, Math.round(note.end * slotsPerSecond));
    starts.set(start, [...(starts.get(start) ?? []), note]);
    ends.set(end, [...(ends.get(end) ?? []), note]);
  }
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
    for (const size of rhythmicValues) {
      if (size > remaining) continue;
      const notes = [...active.values()].map(note => {
        if (!attacks.has(note)) return `-.${note.string}`;
        const properties = new Set((note.techniques ?? []).map(technique => effects[technique]));
        if (note.bend) properties.add(`b (0 ${2 * note.bend})`);
        return `${note.fret}.${note.string}${properties.size ? `{${[...properties].join(' ')}}` : ''}`;
      });
      const token = notes.length === 0 ? 'r' : notes.length === 1 ? notes[0] : `(${notes.join(' ')})`;
      beats.push(`:${slotsPerBar / size} ${token}`);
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

export function parseScore(draft: Draft, track: Track, duration: number, title: string) {
  const settings = new Settings();
  const score = importer.ScoreLoader.loadAlphaTex(toAlphaTex(draft, track, duration), settings);
  score.title = title;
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
