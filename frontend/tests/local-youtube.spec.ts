import { expect, test } from '@playwright/test';

test('one YouTube submission isolates locally and exposes both synchronized audio tracks', async ({ page }) => {
  const url = process.env.RIFFLY_REAL_LOCAL_URL;
  test.skip(!url, 'Requires a reachable real recording and the local CUDA profile.');
  test.setTimeout(420_000);

  await page.goto('/#new');
  await expect(page.getByRole('button', { name: 'Archivo de audio', exact: true, pressed: true })).toBeVisible();
  await expect(page.getByLabel('Aislamiento de instrumentos')).toHaveValue('bs-roformer-6s');
  await expect(page.locator('.provider-help')).toContainText('Dettato + TabCNN · local');
  await expect(page.getByText('El audio se enviará a', { exact: false })).toHaveCount(0);
  await page.getByRole('button', { name: 'YouTube', exact: true }).click();
  await page.getByRole('textbox', { name: 'URL de YouTube' }).evaluate((input, url) => {
    const clipboardData = new DataTransfer();
    clipboardData.setData('text/plain', url!);
    input.dispatchEvent(new ClipboardEvent('paste', { clipboardData, bubbles: true, cancelable: true }));
  }, url);
  await expect(page.getByLabel('Aislamiento de instrumentos')).toHaveValue('bs-roformer-6s');
  await expect(page.getByLabel('Aislamiento de instrumentos').locator('option', { hasText: 'HTDemucs' }).last())
    .toContainText('CPU');
  const model = process.env.RIFFLY_REAL_LOCAL_MODEL ?? 'bs-roformer-6s';
  await page.getByLabel('Aislamiento de instrumentos').selectOption(model);
  await page.getByRole('combobox', { name: 'Instrumento', exact: true }).selectOption('guitar');
  const pending = page.waitForResponse(response => response.url().endsWith('/api/youtube/jobs'));
  await page.getByRole('button', { name: 'Crear tablatura' }).click({ timeout: 60_000 });
  const created = await pending;
  expect(created.status()).toBe(202);
  const job = await created.json();
  expect(job.isolation_model).toBe(model);
  console.log('Transcripción local', job.id);
  await expect.poll(async () => {
    const result = await page.request.get(`/api/jobs/${job.id}`);
    return (await result.json()).status;
  }, { timeout: 360_000, intervals: [1100] }).toMatch(/^(ready|failed)$/);
  const final = await (await page.request.get(`/api/jobs/${job.id}`)).json();
  expect(final.status, final.error).toBe('ready');
  expect(final.has_isolated).toBe(true);
  const labels: Record<string, string> = {
    'bs-roformer-6s': 'BS-RoFormer-SW', 'mel-guitar-torch': 'Becruily', 'demucs-6s-cpu': 'HTDemucs',
  };
  expect(final.isolated_by).toContain(labels[model]);
  expect(final.score.notes.length).toBeGreaterThan(0);
  await expect(page.getByRole('heading', { name: 'Editar tablatura' })).toBeVisible();
  const selector = page.getByRole('combobox', { name: 'Pista de audio' });
  await page.getByRole('button', { name: 'Reproducir', exact: true }).click();
  await expect.poll(() => page.locator('audio').evaluate(audio => (audio as HTMLAudioElement).currentTime)).toBeGreaterThan(0.6);
  await selector.selectOption('isolated');
  await expect.poll(() => page.locator('audio').evaluate(audio => (audio as HTMLAudioElement).currentTime)).toBeGreaterThan(0.5);
  await expect(page.locator('.at-cursor-beat')).toBeVisible();
  for (const track of ['original', 'isolated']) {
    const response = await page.request.get(`/api/jobs/${job.id}/audio/${track}`, { headers: { Range: 'bytes=0-31' } });
    expect(response.status()).toBe(206);
    expect((await response.body()).subarray(0, 4).toString()).toBe('RIFF');
  }
});
