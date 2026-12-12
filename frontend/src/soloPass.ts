import type { Draft, Note } from './model';

type Group = Note[];
type Step = { source: Note; string: number; fret: number; pitch: number; anchor: number; cost: number; prev?: Step };
export interface SoloPass {
  draft: Draft;
  parallel: boolean;
  phrases: { start: number; end: number; omitted: number; moved: number }[];
}

// Build a practice arrangement, never a correction to the inferred performance.
// The notes in each group are alternatives, not extra pitches to synthesize.
function trace(groups: Group[], tuning: number[]): Step[] {
  const frets = groups.flat().map(n => n.fret).filter(Boolean).sort((a,b) => a-b);
  const center = frets[Math.floor(frets.length / 2)] ?? 0;
  // Keep the underlying arranger's open-string pedal in practice mode.
  const opens = new Map<number, number>();
  for (const n of groups.flat()) {
    if (!n.fret) opens.set(n.string, (opens.get(n.string) ?? 0) + 1);
  }
  let frontier: Step[] = [];
  for (const [index, group] of groups.entries()) {
    const next: Step[] = [];
    for (const source of group) {
      const pitch = tuning[source.string - 1] + source.fret;
      tuning.forEach((open, i) => {
        const string = i + 1;
        const fret = pitch - open;
        if (fret < 0 || fret > 24) return;
        if (string !== source.string && !source.fret && (opens.get(source.string) ?? 0) >= 4) return;
        const occupiesPedal = fret > 0 && (opens.get(string) ?? 0) >= 4 && source.string !== string;
        const position = (string === source.string ? 0 : .65) +
          (occupiesPedal ? 4 : 0) +
          (fret ? .14 * Math.abs(fret - center) : center > 5 ? 1 : 0);
        let best: Step | undefined;
        const home = Math.max(1, fret - 2);
        if (!frontier.length) best = { source, string, fret, pitch, anchor: home, cost: position };
        for (const prev of frontier) {
          const dt = source.start - prev.source.start;
          if (dt <= 0 || prev.source.end - source.start > .035) continue;
          const shift = fret && prev.fret ? Math.abs(fret - prev.fret) : 0;
          const crossing = Math.abs(string - prev.string);
          const interval = Math.abs(pitch - prev.pitch);
          // Track the whole hand, so a sequence of small jumps cannot
          // hide a large cumulative stretch across a fast ascending run.
          const span = fret >= 10 ? 4 : 3;
          const anchor = fret ? Math.max(fret-span, Math.min(prev.anchor, fret)) : prev.anchor;
          const motion = 1.25 * Math.abs(anchor-prev.anchor) + .21 * shift + .7 * Math.max(0, shift-4) ** 2 +
            1.65 * crossing + 1.3 * Math.max(0, crossing-1);
          // Switching from the lower to the upper voice of successive
          // harmonies makes a smooth-looking but often spurious melody.
          const prior = groups[index-1];
          const rank = (notes: Group, value: number) =>
            notes.filter(n => tuning[n.string-1] + n.fret < value).length;
          const switched = group.length === 2 && prior.length === 2 &&
            rank(group, pitch) !== rank(prior, prev.pitch);
          const cost = prev.cost + position + .35 * interval + motion * Math.min(1.6, .1 / dt)
            + (switched ? 2 : 0);
          if (!best || cost < best.cost) best = { source, string, fret, pitch, anchor, cost, prev };
        }
        if (best) next.push(best);
      });
    }
    if (!next.length) return [];
    frontier = next;
  }
  const steps: Step[] = [];
  let last: Step | undefined = frontier.sort((a,b) => a.cost - b.cost)[0];
  while (last) { steps.push(last); last = last.prev; }
  return steps.reverse();
}

function marked(note: Note) {
  return note.bend || note.techniques?.length;
}

type Voice = 'lower' | 'upper';

// A moving interval is evidence for two lines, not for two players.
// Only allow a missing partner for a single intervening attack.
function separate(notes: Note[], tuning: number[], voice: Voice) {
  const pitch = (n: Note) => tuning[n.string-1] + n.fret;
  const pairs: Group[] = [];
  for (const n of notes) {
    const last = pairs.at(-1);
    // Two pick attacks in a doubled octave may be staggered. Only extend
    // the window for overlapping octaves, still requiring a moving series.
    const octave = last?.length === 1 && last[0].end > n.start &&
      Math.abs(pitch(last[0]) - pitch(n)) === 12;
    if (last && n.start - last[0].start <= (octave ? .055 : .045) && !last.some(p => p.string === n.string)) last.push(n);
    else pairs.push([n]);
  }
  const muted = new Set<Note>();
  const spans: SoloPass['phrases'] = [];
  // An isolated high sustain can interrupt a fast repeated bass line.
  // Keep the sustain in the upper and complete arrangements.
  if (voice === 'lower') {
    for (let i = 1; i + 1 < notes.length; i++) {
      const [a, high, b] = [notes[i-1], notes[i], notes[i+1]];
      if (marked(a) || marked(b) || marked(high) || high.start <= a.start + .025 ||
          b.start <= high.start + .025 || b.start - a.start > .15 ||
          pitch(a) !== pitch(b) || pitch(high) - pitch(a) < 19 ||
          high.end < b.end || Math.abs(high.string - a.string) < 3) continue;
      const repeats = notes.slice(i+2, i+7).some(n => n.start > b.start + .04 &&
        n.start - b.start < .16 && pitch(n) === pitch(a));
      if (repeats && !notes[i-2]?.techniques?.length) {
        muted.add(high);
        spans.push({ start: a.start, end: high.end, omitted: 1, moved: 0 });
      }
    }
  }
  const distance = (g: Group) => Math.abs(pitch(g[0]) - pitch(g[1]));
  const valid = (g: Group) => g.length === 2 && !g.some(marked) && distance(g) >= 2 &&
    distance(g) <= 12 && Math.abs(g[0].end - g[1].end) <= .075;
  for (let i = 0; i < pairs.length; i++) {
    if (!valid(pairs[i]) || pairs[i-1]?.some(marked)) continue;
    const series = [pairs[i]];
    let last = i;
    for (let j = i + 1; j < pairs.length; j++) {
      const current = pairs[j];
      const dt = current[0].start - pairs[j-1][0].start;
      const octaves = valid(current) && distance(current) === 12 && distance(pairs[i]) === 12;
      if (dt < (octaves ? .045 : .055) || dt > .36 || pairs[j-1].some(n => n.end > current[0].start + .055)) break;
      if (current.length === 1 && j === last+1 && !marked(current[0])) continue;
      if (!valid(current) || Math.abs(distance(current) - distance(pairs[i])) > 1) break;
      series.push(current);
      last = j;
    }
    const ordered = series.map(g => [...g].sort((a,b) => pitch(a)-pitch(b)));
    const fast = (pairs[last][0].start - pairs[i][0].start) <= .16 * (last-i);
    if (fast && series.length >= 4 && series.length >= .7 * (last-i+1) &&
        new Set(ordered.map(g => pitch(g[0]))).size >= 3 &&
        new Set(ordered.map(g => pitch(g[1]))).size >= 3) {
      for (const pair of ordered) muted.add(pair[voice === 'lower' ? 1 : 0]);
      spans.push({ start: pairs[i][0].start, end: Math.max(...pairs[last].map(n => n.end)),
        omitted: series.length, moved: 0 });
    }
    i = last;
  }
  return { notes: notes.filter(n => !muted.has(n)), spans };
}

export function soloPass(draft: Draft, voice: Voice = 'lower'): SoloPass {
  const settings = draft.fingering;
  if (!settings || settings.instrument === 'bass' || settings.mode === 'rhythm')
    return { draft, phrases: [], parallel: false };
  const ordered = [...draft.notes].sort((a,b) => a.start-b.start);
  const { notes: melody, spans: phrases } = separate(ordered, settings.tuning, voice);
  const parallel = phrases.length > 0;
  const groups: Group[] = [];
  for (const n of melody) {
    const last = groups.at(-1);
    if (last && n.start - last[0].start <= .032 && !last.some(p => p.string === n.string)) last.push(n);
    else groups.push([n]);
  }
  const notes: Note[] = [];
  let heldUntil = 0;
  for (let i = 0; i < groups.length;) {
    const current = groups[i];
    const start = current[0].start;
    const eligible = (g: Group) => g.length <= 3 && g.every(n => !marked(n) && n.end-n.start <= .18);
    if (heldUntil > start || !eligible(current) || groups[i-1]?.some(marked)) {
      notes.push(...current);
      heldUntil = Math.max(heldUntil, ...current.map(n => n.end));
      i++;
      continue;
    }
    let j = i + 1;
    while (j < groups.length && eligible(groups[j])) {
      const gap = groups[j][0].start - groups[j-1][0].start;
      if (gap < .045 || gap > .15) break;
      j++;
    }
    // Keep an overlapping tail in its original voicing. Otherwise one late
    // pickup can veto an entire preceding phrase or collide on a new string.
    while (j > i + 1 && j < groups.length && groups[j-1].some(n => n.end > groups[j][0].start)) j--;
    const run = groups.slice(i,j);
    const raw = run.flat();
    heldUntil = Math.max(...raw.map(n => n.end));
    const singles = run.filter(g => g.length === 1);
    // Don't collapse repeated chord shapes, sustained arpeggios or linked techniques.
    const safe = run.length >= 6 && singles.length >= Math.max(3, run.length / 3) &&
      run.filter(g => g.length === 3).length <= 1 &&
      heldUntil <= (groups[j]?.[0].start ?? Infinity) &&
      new Set(singles.map(([n]) => settings.tuning[n.string-1] + n.fret)).size >= 3;
    const path = safe ? trace(run, settings.tuning) : [];
    const moved = path.filter(s => s.string !== s.source.string).length;
    if (path.length && (path.length < raw.length || moved)) {
      phrases.push({ start, end: heldUntil, omitted: raw.length - path.length, moved });
      path.forEach(({source,string,fret}, k) => {
        const end = Math.min(source.end, path[k+1]?.source.start ?? Infinity);
        notes.push({ ...source, string, fret, end });
      });
    } else notes.push(...raw);
    i = j;
  }
  phrases.sort((a,b) => a.start-b.start);
  const ranges: SoloPass['phrases'] = [];
  for (const phrase of phrases) {
    const previous = ranges.at(-1);
    if (previous && previous.end >= phrase.start) {
      previous.end = Math.max(previous.end, phrase.end);
      previous.omitted += phrase.omitted;
      previous.moved += phrase.moved;
    } else ranges.push(phrase);
  }
  return { draft: phrases.length ? { ...draft, notes } : draft, phrases: ranges, parallel };
}
