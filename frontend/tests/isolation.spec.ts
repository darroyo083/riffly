import { expect, test } from '@playwright/test';

test('local isolation saves a playable guitar stem and reuses a completed job', async ({ page }) => {
  const fixture = process.env.RIFFLY_TEST_ISOLATION_AUDIO;
  test.skip(!fixture, 'Requires a running isolation model and a real audio fixture.');

  await page.goto('/');
  await page.getByRole('button', { name: 'Aislamiento local' }).click();
  await page.getByLabel('Archivo de audio').setInputFiles(fixture!);
  await page.getByLabel('Modelo').selectOption({ value: 'demucs-6s' });
  const submit = async () => {
    const pending = page.waitForResponse(response => response.url().endsWith('/api/isolation/jobs') &&
      response.request().method() === 'POST');
    await page.getByRole('button', { name: 'Aislar instrumentos' }).click();
    const response = await pending;
    expect(response.status()).toBe(202);
    return response.json();
  };

  const job = await submit();
  const downloadUrl = `/api/isolation/jobs/${job.id}/audio/guitar?download=true`;
  const link = page.locator(`a[href="${downloadUrl}"]`);
  await expect(link).toBeVisible({ timeout: 90_000 });
  const wave = await page.request.get(downloadUrl, { headers: { Range: 'bytes=0-31' } });
  expect(wave.status()).toBe(206);
  expect((await wave.body()).subarray(0, 4).toString()).toBe('RIFF');
  expect(await submit()).toMatchObject({ id: job.id, reused: true });
});
