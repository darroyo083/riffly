import { test, expect } from '@playwright/test';

const jobId = '00000000-0000-4000-8000-000000000002'; // placeholder; set RIFFLY_DEEPLINK_JOB for a ready test job
const missing = '00000000-0000-4000-8000-000000000001';

test('direct job link opens editor and survives refresh', async ({page}) => {
  const id = process.env.RIFFLY_DEEPLINK_JOB ?? jobId;
  const job = await page.request.get(`/api/jobs/${id}`);
  test.skip(job.status() !== 200 || (await job.json()).status !== 'ready', 'Requires an existing ready test job');
  await page.goto(`/#job=${id}`);
  await expect(page.getByRole('heading', {name:'Editar tablatura'})).toBeVisible();
  await expect(page).toHaveURL(new RegExp(`#job=${id}$`));
  await page.reload();
  await expect(page.getByRole('heading', {name:'Editar tablatura'})).toBeVisible();
  await page.getByRole('button', {name:'Biblioteca',exact:true}).click();
  await expect(page).not.toHaveURL(/#job=/);
  await expect(page.locator('.catalog')).toBeVisible();
});

test('malformed and missing links leave UI usable', async ({page}) => {
  await page.goto('/#job=bad');
  await expect(page.getByRole('alert')).toContainText('enlace');
  await expect(page.locator('.catalog')).toBeVisible();
  await page.goto(`/#job=${missing}`);
  await expect(page.getByRole('alert')).toBeVisible();
  await expect(page.locator('.catalog')).toBeVisible();
  await page.getByRole('button', {name:'Nueva transcripción'}).click();
  await expect(page).toHaveURL(/#new$/);
});
