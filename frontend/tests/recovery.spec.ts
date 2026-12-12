import { expect, test } from '@playwright/test';
import { randomUUID } from 'node:crypto';

test('a failed transcription can be retried and deleted from history', async ({ page }) => {
  const title = `reintento-prueba-${randomUUID()}`;
  const filename = `${title}.wav`;
  await page.goto('/#new');
  await page.getByLabel('Archivo de audio').setInputFiles({
    name: filename, mimeType: 'audio/wav', buffer: Buffer.from('archivo de prueba inválido'),
  });
  const submitted = page.waitForResponse(response => response.url().endsWith('/api/jobs') &&
    response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Crear tablatura' }).click();
  const { id } = await (await submitted).json();
  const retry = page.getByRole('button', { name: 'Reintentar transcripción' });
  await expect(retry).toBeVisible();
  await expect(page.getByText('Tiempo transcurrido', { exact: false })).toBeVisible();
  const retried = page.waitForResponse(response => response.url().endsWith(`/api/jobs/${id}/retry`));
  await retry.click();
  const response = await retried;
  expect(response.status()).toBe(202);
  expect(await response.json()).toMatchObject({ id, status: 'queued' });
  await expect(retry).toBeVisible();
  page.once('dialog', dialog => dialog.accept());
  const removed = page.waitForResponse(response => response.url().endsWith(`/api/jobs/${id}`) &&
    response.request().method() === 'DELETE');
  await page.getByRole('button', { name: `Eliminar ${title}`, exact: true }).click();
  expect((await removed).status()).toBe(204);
  await expect(page.getByRole('button', { name: `Eliminar ${title}`, exact: true })).toHaveCount(0);
  expect((await page.request.get(`/api/jobs/${id}`)).status()).toBe(404);
});
