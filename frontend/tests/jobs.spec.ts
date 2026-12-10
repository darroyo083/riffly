import { expect, test } from '@playwright/test';

test('chooses a separator, shows progress, cancels and retries, pages and deletes', async ({ page }) => {
  const started = {
    id: 'target', track: 'guitar', name: 'riff.wav', status: 'detecting', created: 4, separate: true,
    score: null, progress: 65, error: null, elapsed: 3, provider_retries: 1,
    provider_event: { stage: 'detecting', provider: 'Test Notes', outcome: 'retry' },
  };
  const failed = { ...started, id: 'old', name: 'old.wav', status: 'failed', created: 1 };
  let current = { ...started, status: 'cancelled' };
  let submitted = false;
  let deleted = false;
  await page.route('**/api/**', async route => {
    const url = new URL(route.request().url());
    const method = route.request().method();
    let json: unknown;
    if (url.pathname === '/api/capabilities') {
      json = { transcriber: 'Test Notes', separator: 'Test Stem', isolated_stems: ['guitar'], separators: [
        { id: 'test-stem', name: 'Test Stem', stems: ['guitar'] },
      ] };
    } else if (url.pathname === '/api/jobs' && method === 'POST') {
      expect(route.request().postData()).toMatch(/name="provider"\r\n\r\ntest-stem/);
      submitted = true;
      current = started;
      json = current;
    } else if (url.pathname === '/api/jobs') {
      const secondPage = Number(url.searchParams.get('offset')) > 0;
      json = { items: secondPage ? (deleted ? [] : [failed]) : (submitted ? [current] : []),
        next_offset: secondPage || deleted || !submitted ? null : 12, total: 2 };
    } else if (url.pathname === '/api/jobs/target/cancel') {
      current = { ...current, status: 'cancelled', progress: 0 };
      json = current;
    } else if (url.pathname === '/api/jobs/target/retry') {
      current = started;
      json = current;
    } else if (url.pathname === '/api/jobs/old' && method === 'DELETE') {
      deleted = true;
      json = { deleted: true };
    } else if (url.pathname === '/api/jobs/target') json = current;
    else throw new Error(`Unexpected request ${method} ${url.pathname}`);
    await route.fulfill({ json });
  });
  await page.goto('/');
  await page.getByLabel('Archivo de audio').setInputFiles({
    name: 'riff.wav', mimeType: 'audio/wav', buffer: Buffer.from('fake fixture'),
  });
  await page.getByLabel('Aislar el instrumento de la mezcla').check();
  await expect(page.getByLabel('Separador preferido')).toHaveValue('auto');
  await page.getByLabel('Separador preferido').selectOption('test-stem');
  await page.getByRole('button', { name: 'Crear tablatura' }).click();
  await expect(page.getByRole('heading', { name: 'Detectando notas' })).toBeVisible();
  await expect(page.getByText('Tiempo: 0:03 · Proveedor: Test Notes · Reintentos del proveedor: 1')).toBeVisible();
  await page.getByRole('button', { name: 'Cancelar', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Cancelada' })).toBeVisible();
  await page.getByRole('button', { name: 'Reintentar' }).click();
  await expect(page.getByRole('heading', { name: 'Detectando notas' })).toBeVisible();
  await page.getByRole('button', { name: 'Siguiente' }).click();
  await expect(page.getByText('Página 2')).toBeVisible();
  page.once('dialog', dialog => dialog.accept());
  await page.getByRole('button', { name: 'Eliminar old' }).click();
  await expect(page.getByRole('button', { name: 'Eliminar old' })).toHaveCount(0);
  expect(deleted).toBe(true);
});
