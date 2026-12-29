import { expect, test } from '@playwright/test';
import { parseScore } from '../src/notation';
import type { Draft } from '../src/model';

// Synthetic fixture: a sustained note across a bar followed by a hammer-on.
const draft: Draft = {
  bpm: 120,
  notes: [
    { start: 0, end: 3.25, string: 1, fret: 2, bend: 0, confidence: 1 },
    { start: 3.25, end: 3.5, string: 1, fret: 4, bend: 0, confidence: 1, techniques: ['hammer_on'] },
    { start: 3.5, end: 3.75, string: 1, fret: 6, bend: 0, confidence: 1 },
  ],
};

test('duration ties remain in the score and hammer-ons survive', () => {
  const score = parseScore(draft, 'guitar', 4, 'Duration tie fixture');
  const notes = score.tracks[0].staves[0].bars.flatMap(bar =>
    bar.voices.flatMap(voice => voice.beats.flatMap(beat => beat.notes)));
  expect(notes.filter(note => !note.isTieDestination)).toHaveLength(3);
  expect(notes.some(note => note.isTieOrigin)).toBe(true);
  expect(notes.some(note => note.isTieDestination)).toBe(true);
  expect(notes.some(note => note.isHammerPullOrigin)).toBe(true);
});

test('tablature hides only duration-tie arcs', async ({ page }) => {
  const job = {
    id: 'duration-tie-fixture', name: 'Duration tie fixture.wav', track: 'guitar',
    separate: false, bpm: 120, created: 1, status: 'ready', progress: 100,
    duration: 4, score: draft, parts: [], error: null, warning: null,
    detail: null, elapsed: 0, has_isolated: false, isolated_by: null, revision: 0,
  };
  // Four seconds of silence, no real recording or external service.
  const wave = Buffer.alloc(44 + 4 * 8000 * 2);
  wave.write('RIFF', 0); wave.writeUInt32LE(wave.length - 8, 4);
  wave.write('WAVEfmt ', 8); wave.writeUInt32LE(16, 16);
  wave.writeUInt16LE(1, 20); wave.writeUInt16LE(1, 22);
  wave.writeUInt32LE(8000, 24); wave.writeUInt32LE(16000, 28);
  wave.writeUInt16LE(2, 32); wave.writeUInt16LE(16, 34);
  wave.write('data', 36); wave.writeUInt32LE(wave.length - 44, 40);
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname;
    if (path.includes('/audio/')) return route.fulfill({ contentType: 'audio/wav', body: wave });
    return route.fulfill({ json: path.endsWith('/jobs') ? [job] :
      path.endsWith('/duration-tie-fixture') ? job : [] });
  });
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.setViewportSize({ width: 1700, height: 920 });
  await page.goto('/');
  await page.locator('.track').filter({ hasText: 'Duration tie fixture' }).first().click();
  const surface = page.locator('.at-surface svg');
  await expect(surface.first()).toBeVisible();
  const curveCount = () => page.locator('.at-surface svg path').evaluateAll(paths =>
    paths.filter(path => (path.getAttribute('d') ?? '').match(/C/g)?.length === 2).length);
  // One technical slur remains; the two duration arcs must not be drawn.
  await expect.poll(curveCount).toBe(1);
  for (const fret of [2, 4, 6]) {
    const number = surface.locator('text[style*="dominant-baseline: middle"]')
      .filter({ hasText: new RegExp('^' + fret + '$') });
    await expect(number.first()).toBeVisible();
  }
  expect(errors).toEqual([]);
});
