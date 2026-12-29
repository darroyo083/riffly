import { expect, test } from '@playwright/test';

test('balanced refinement is the default when maximum precision is selected', async ({ page }) => {
  const submitted: string[] = [];
  await page.route('**/api/**', async route => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith('/capabilities')) return route.fulfill({ json: {
      transcriber: 'Local', separator: null, original_transcriber: null, isolated_stems: ['guitar'],
      local_models: [{ id: 'local', label: 'Local test', device: 'cuda', stems: ['guitar'] }],
      local_transcriber: 'Dettato + TabCNN', precision_ready: true, muscriptor_sizes: ['medium'],
    } });
    if (path.endsWith('/jobs') && route.request().method() === 'POST') {
      submitted.push(route.request().postData() ?? '');
      // Stop before inference: this test is only about the profile sent by the form.
      return route.fulfill({ status: 422, json: { detail: 'Mock submission' } });
    }
    return route.fulfill({ json: [] });
  });
  await page.goto('/#new');
  await expect(page.getByLabel('Aislamiento de instrumentos')).toHaveValue('local');
  await page.getByLabel(/Máxima precisión/).check();
  const review = page.getByLabel('Verificación de ataques');
  await expect(review).toHaveValue('balanced');
  await page.getByLabel('Archivo de audio').setInputFiles({
    name: 'fixture.wav', mimeType: 'audio/wav', buffer: Buffer.from('mock'),
  });
  await page.getByRole('button', { name: 'Crear tablatura' }).click();
  await expect.poll(() => submitted.length).toBe(1);
  expect(submitted[0]).toContain('precision-balanced');
  await expect(page.getByText('Mock submission')).toBeVisible();
  await review.selectOption('');
  await expect(review).toHaveValue('');
});
