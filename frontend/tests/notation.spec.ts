import { expect, test } from '@playwright/test';
import { importer } from '@coderline/alphatab';
import { exportScore, parseScore, toAlphaTex } from '../src/notation';
import type { Draft, Note, Technique } from '../src/model';

function note(start: number, fret: number, techniques: Technique[], bend = 0): Note {
  return { start, end: start + 0.25, fret, string: 1, confidence: 1, bend, techniques };
}

test('Drop D, consecutive legato, slide, vibrato, palm mute and bend survive GP7 export', () => {
  const draft: Draft = {
    bpm: 120,
    fingering: { mode: 'solo', instrument: 'electric', tuning: [64, 59, 55, 50, 45, 38] },
    notes: [
      note(0, 5, ['hammer_on']), note(0.25, 7, ['pull_off']), note(0.5, 5, ['slide']),
      note(0.75, 4, ['legato_slide']), note(1, 8, ['vibrato']), note(1.25, 9, ['palm_mute'], 2),
    ],
  };
  const original = parseScore(draft, 'guitar', 2, 'Legato');
  const roundTrip = importer.ScoreLoader.loadScoreFromBytes(exportScore(original, 'gp'));
  const staff = roundTrip.tracks[0].staves[0];
  const notes = staff.bars.flatMap(bar => bar.voices.flatMap(voice => voice.beats.flatMap(beat => beat.notes)));
  expect(staff.tuning).toEqual(draft.fingering?.tuning);
  expect(notes.map(n => n.fret)).toEqual([5, 7, 5, 4, 8, 9]);
  expect(notes[0].isHammerPullOrigin).toBe(true);
  expect(notes[1].isHammerPullOrigin).toBe(true);
  expect(notes[2].slideOutType).not.toBe(0);
  expect(notes[3].slideOutType).not.toBe(0);
  expect(notes[4].vibrato).not.toBe(0);
  expect(notes[5].isPalmMute).toBe(true);
  expect(Math.max(...(notes[5].bendPoints ?? []).map(point => point.value))).toBe(4);
  expect(Buffer.from(exportScore(original, 'mid')).subarray(0, 4).toString()).toBe('MThd');
});

test('fast attacks and reattacks remain distinct while another string sustains', () => {
  const draft: Draft = { bpm: 60, notes: [
    { ...note(0, 3, []), string: 6, end: 0.5 },
    { ...note(0.1, 5, []), end: 0.122 },
    { ...note(0.123, 5, []), end: 0.25 },
    { ...note(0.145, 8, []), string: 2, end: 0.26 },
  ] };
  const score = parseScore(draft, 'guitar', 1, 'Arpegio');
  const beats = score.tracks[0].staves[0].bars.flatMap(bar => bar.voices[0].beats);
  expect(beats.flatMap(beat => beat.notes.filter(n => !n.isTieDestination))).toHaveLength(4);
  expect(beats.some(beat => beat.notes.some(n => n.string === 6 && n.isTieDestination))).toBe(true);
  expect(toAlphaTex(draft, 'guitar', 1)).toMatch(/:(128|256)\b/);
  const practice = parseScore(draft, 'guitar', 1, 'Arpegio', 'practice');
  const attacks = practice.tracks[0].staves[0].bars.flatMap(bar =>
    bar.voices[0].beats.flatMap(beat => beat.notes.filter(n => !n.isTieDestination)
      .map(n => [beat.absolutePlaybackStart, n.string, n.fret])));
  expect(attacks).toHaveLength(4);
  expect(new Set(attacks.map(([tick]) => tick)).size).toBe(4);
});

test('practice notation simplifies delayed attacks and releases without losing a voice', () => {
  const draft: Draft = { bpm: 120, notes: [
    { ...note(0.022, 3, []), string: 6, end: 0.771 },
    { ...note(0.259, 1, []), string: 2, end: 0.493 },
    { ...note(0.513, 4, ['palm_mute']), string: 2, end: 0.771 },
  ] };
  const toBeats = (mode: 'precise' | 'practice') => parseScore(draft, 'guitar', 2, 'Ritmo', mode)
    .tracks[0].staves[0].bars.flatMap(bar => bar.voices[0].beats);
  const precise = toBeats('precise');
  const practice = toBeats('practice');
  expect(practice.length).toBeLessThan(precise.length);
  const attacks = practice.flatMap(beat => beat.notes.filter(n => !n.isTieDestination)
    .map(n => ({ pitch: [7 - n.string, n.fret], time: beat.absolutePlaybackStart / 1920 })));
  expect(attacks.map(n => n.pitch)).toEqual([[6, 3], [2, 1], [2, 4]]);
  for (const [index, attack] of attacks.entries()) {
    expect(Math.abs(attack.time - draft.notes[index].start)).toBeLessThanOrEqual(0.035);
  }
  expect(practice.some(beat => beat.notes.some(n => n.isPalmMute))).toBe(true);
});
