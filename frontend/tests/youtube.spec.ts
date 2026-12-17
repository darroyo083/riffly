import { expect, test } from '@playwright/test';

const official = process.env.RIFFLY_TEST_VIDEO_URL ?? '';

test('pasting a real YouTube link imports an excerpt with playback and cached reuse', async ({ page }) => {
  test.skip(!official, 'Set RIFFLY_TEST_VIDEO_URL to a permitted recording longer than 14 seconds.');
  await page.goto('/#new');
  await page.getByRole('button', { name: 'YouTube', exact: true }).click();
  await page.getByRole('textbox', { name: 'URL de YouTube' }).evaluate((input, url) => {
    const clipboardData = new DataTransfer();
    clipboardData.setData('text/plain', url);
    input.dispatchEvent(new ClipboardEvent('paste', { clipboardData, bubbles: true, cancelable: true }));
  }, official);
  await expect(page.getByText(/YouTube · \d+:\d{2}/).first()).toBeVisible({ timeout: 45_000 });
  await page.getByRole('combobox', { name: 'Parte a transcribir' }).selectOption('clip');
  await page.getByLabel('Inicio', { exact: true }).fill('0:02');
  await page.getByLabel('Final', { exact: true }).fill('0:14');
  const body = page.waitForResponse(response => response.url().endsWith('/api/youtube/jobs'), { timeout: 45000 });
  await page.getByRole('button', { name: 'Crear tablatura' }).click();
  const response = await body;
  expect(response.status()).toBe(202);
  const created = await response.json();
  await expect(page.getByRole('heading', { name: 'Editar tablatura' })).toBeVisible({ timeout: 180_000 });
  await expect(page.locator('.score-scroll svg').first()).toBeVisible();
  await expect(page.getByRole('row').nth(1)).toBeVisible();
  await expect(page.getByRole('link', { name: 'Ver en YouTube' })).toHaveAttribute('href', /t=2s/);
  await page.getByRole('button', { name: 'Reproducir', exact: true }).click();
  await expect.poll(() => page.locator('audio').evaluate(audio => (audio as HTMLAudioElement).currentTime)).toBeGreaterThan(0.15);
  expect(await page.locator('audio').evaluate(audio => (audio as HTMLAudioElement).duration)).toBeCloseTo(12, 1);
  await expect(page.locator('.at-cursor-beat')).toBeVisible();
  const cached = await page.request.post('/api/youtube/jobs', {
    data: { url: official, start: 2, end: 14,
      isolation_model: created.isolation_model },
  });
  expect(cached.ok()).toBeTruthy();
  expect(await cached.json()).toMatchObject({ id: created.id, reused: true });
});

test('invalid YouTube URL leaves a manual upload route', async ({ page }) => {
  await page.goto('/#new');
  await page.getByRole('button', { name: 'YouTube', exact: true }).click();
  const policyLink = page.getByRole('link', { name: 'Privacidad y condiciones', exact: true });
  await expect(policyLink).toHaveAttribute('href', '/privacidad.html');
  const policy = await page.request.get('/privacidad.html');
  expect(policy.ok()).toBe(true);
  expect(await policy.text()).toContain('yt-dlp');
  await page.getByRole('textbox', { name: 'URL de YouTube' }).fill('https://example.com/watch?v=TestVideo01');
  await page.getByRole('button', { name: 'Ver vídeo' }).click();
  await expect(page.getByRole('alert')).toContainText('enlaces HTTPS oficiales');
  await page.getByRole('button', { name: 'Subir el audio manualmente' }).click();
  await expect(page.getByRole('button', { name: 'Elige o arrastra un audio', exact: false })).toBeVisible();
});

test('a second YouTube video imports the full recording', async ({ request }) => {
  const url = process.env.RIFFLY_TEST_FULL_VIDEO_URL;
  test.skip(!url, 'Set RIFFLY_TEST_FULL_VIDEO_URL to a permitted full recording.');
  const lookup = await request.post('/api/youtube/resolve', { data: { url }, timeout: 45000 });
  expect(lookup.ok()).toBeTruthy();
  const video = await lookup.json();
  expect(video.title.trim().length).toBeGreaterThan(0);
  expect(video.duration).toBeGreaterThan(170);
  const response = await request.post('/api/youtube/jobs', { data: { url }, timeout: 45000 });
  expect(response.status()).toBe(202);
  const submitted = await response.json();
  expect(submitted.extension).toBe('.wav');
  let final: { status?: string; duration?: number; error?: string; score?: { notes: unknown[] } } = {};
  await expect.poll(async () => {
    final = await (await request.get(`/api/jobs/${submitted.id}`)).json();
    return final.status;
  }, { timeout: 180_000, intervals: [1500] }).toMatch(/^(ready|failed)$/);
  expect(final.status, final.error).toBe('ready');
  expect(typeof final.duration).toBe('number');
  expect(Math.abs(final.duration! - video.duration)).toBeLessThan(1);
  expect(final.score?.notes.length).toBeGreaterThan(0);
});
