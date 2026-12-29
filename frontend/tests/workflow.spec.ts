import { expect, test } from '@playwright/test';
import { importer } from '@coderline/alphatab';
import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';

const fixtures = resolve(process.env.RIFFLY_TEST_FIXTURES ?? '../.lab/fixtures');

async function useRemoteTranscription(page: import('@playwright/test').Page) {
  const capabilities = await (await page.request.get('/api/capabilities')).json();
  if (capabilities.local_models?.length) {
    await page.getByLabel('Aislamiento de instrumentos').selectOption('');
  }
}

test('real WAV → remote transcription → synced playback → persistent edit → GP7 and MIDI', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('/#new');
  await useRemoteTranscription(page);
  await expect(page.getByText('El audio se enviará a', { exact: false })).toBeVisible();
  await page.getByLabel('Archivo de audio').setInputFiles(resolve(fixtures, 'riff.wav'));
  await page.getByRole('button', { name: 'Crear tablatura' }).click();
  const heading = page.getByRole('heading', { name: 'Editar tablatura' });
  await expect(heading).toBeVisible({ timeout: 180_000 });
  await expect(page.locator('.score-scroll svg').first()).toBeVisible();
  await expect(page.getByRole('row').nth(1)).toBeVisible();
  await page.getByRole('combobox', { name: 'Modo de digitación' }).selectOption('solo');
  await page.getByRole('button', { name: 'Regenerar digitación' }).click();
  await expect(page.getByText('Digitación regenerada.', { exact: false })).toBeVisible();

  await page.getByLabel('Velocidad').selectOption('0.5');
  await page.getByRole('button', { name: 'Repetir', exact: true }).click();
  await page.getByLabel('Hasta (s)').fill('1.2');
  await page.getByLabel('Desde (s)').fill('0.6');
  await page.getByRole('button', { name: 'Reproducir', exact: true }).click();
  await expect.poll(() => page.locator('audio').evaluate(audio => (audio as HTMLAudioElement).currentTime)).toBeGreaterThan(0.7);
  await expect(page.locator('.at-cursor-beat')).toBeVisible();
  await page.getByRole('button', { name: 'Pausar', exact: true }).click();
  expect(await page.locator('audio').evaluate(audio => (audio as HTMLAudioElement).playbackRate)).toBe(0.5);

  await page.getByRole('button', { name: 'Editar', exact: true }).first().click();
  await page.getByLabel('Traste', { exact: true }).fill('2');
  await page.getByRole('button', { name: 'Aplicar nota' }).click();
  await page.getByRole('button', { name: 'Guardar', exact: true }).click();
  await expect(page.getByText('Cambios guardados.')).toBeVisible();
  const gpDownload = page.waitForEvent('download', { timeout: 10_000 });
  await page.getByRole('button', { name: 'Guitar Pro' }).click();
  const gp = await gpDownload;
  expect(gp.suggestedFilename()).toBe('riff.gp');
  const score = importer.ScoreLoader.loadScoreFromBytes(await readFile(await gp.path()));
  const firstNotes = score.tracks[0].staves[0].bars.flatMap(
    bar => bar.voices.flatMap(voice => voice.beats.flatMap(beat => beat.notes))
  );
  expect(firstNotes[0].fret).toBe(2);
  expect(score.tracks[0].staves[0].tuning).toEqual([64, 59, 55, 50, 45, 40]);
  const midiDownload = page.waitForEvent('download', { timeout: 10_000 });
  await page.getByRole('button', { name: 'MIDI', exact: true }).click();
  const midi = await midiDownload;
  expect(midi.suggestedFilename()).toBe('riff.mid');
  const midiBytes = await readFile(await midi.path());
  expect(midiBytes.subarray(0, 4).toString()).toBe('MThd');
  expect(midiBytes.readUInt16BE(8)).toBe(1);

  await page.reload();
  await expect(page.getByRole('heading', { name: 'Editar tablatura' })).toBeVisible();
  await page.getByRole('button', { name: 'Editar', exact: true }).first().click();
  await expect(page.getByLabel('Traste', { exact: true })).toHaveValue('2');
  expect(errors).toEqual([]);
});

test('real MP3 mix → external guitar isolation → switch to isolated audio on mobile', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/#new');
  await useRemoteTranscription(page);
  await expect(page.getByLabel('Aislar el instrumento de la mezcla')).toBeVisible();
  await page.getByLabel('Archivo de audio').setInputFiles(resolve(fixtures, 'mix.mp3'));
  await page.getByLabel('Aislar el instrumento de la mezcla').check();
  await page.getByRole('button', { name: 'Crear tablatura' }).click();
  await expect(page.getByRole('heading', { name: 'Editar tablatura' })).toBeVisible({ timeout: 200_000 });
  await expect(page.locator('.score-scroll svg').first()).toBeVisible();
  await expect(page.getByRole('row').nth(1)).toBeVisible();
  const isolated = page.waitForResponse(response => response.url().endsWith('/audio/isolated'), { timeout: 12_000 });
  await page.getByRole('combobox', { name: 'Pista de audio' }).selectOption('isolated');
  expect([200, 206]).toContain((await isolated).status());
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});
