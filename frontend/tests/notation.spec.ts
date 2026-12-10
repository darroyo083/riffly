import { expect, test } from '@playwright/test';
import { importer } from '@coderline/alphatab';
import { exportScore, parseScore } from '../src/notation';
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
