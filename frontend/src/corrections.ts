import { links, type Note } from './model';

function linked(note?: Note) {
  return note?.techniques?.some(t => links.includes(t));
}

function previous(notes: Note[], note: Note, string: number) {
  return notes.reduce<Note | undefined>((prev, n) =>
    n.string === string && n.start < note.start && (!prev || prev.start < n.start) ? n : prev, undefined);
}

export function positions(notes: Note[], note: Note, tuning: number[]) {
  const pitch = tuning[note.string - 1] + note.fret;
  if (linked(note) || linked(previous(notes, note, note.string))) return [];
  return tuning.flatMap((open, i) => {
    const string = i + 1, fret = pitch - open;
    if (string === note.string || fret < 0 || fret > 24 || linked(previous(notes, note, string))) return [];
    if (notes.some(n => n.string === string && n.start < note.end && note.start < n.end)) return [];
    return [{ string, fret }];
  });
}

export function withoutNote(notes: Note[], target: Note) {
  const prev = previous(notes, target, target.string);
  return notes.filter(n => n !== target).map(n => n === prev && linked(n)
    ? { ...n, techniques: n.techniques!.filter(t => !links.includes(t)) } : n);
}
