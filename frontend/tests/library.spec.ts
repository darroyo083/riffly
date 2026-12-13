import { test, expect } from '@playwright/test';

test('browse, save and find a song and open both import options', async ({page}) => {
  const song = process.env.RIFFLY_PRACTICE_TRACK;
  test.skip(!song, 'Requires a populated local library');
  await page.setViewportSize({width: 320, height: 780});
  await page.goto('/');
  const print = page.locator('.stage-print');
  await expect(print).toBeVisible();
  await expect.poll(()=>print.evaluate(node=>
    (node as HTMLCanvasElement).getContext('2d')!.getImageData(0,0,420,144).data.some(x=>x>0))).toBeTruthy();
  expect(await page.locator('.collection img').count()).toBe(0);
  const search = page.getByRole('searchbox');
  await search.fill(song!);
  const rows = page.locator('.catalog .track');
  await expect(rows.first()).toContainText(song!);
  await page.getByLabel('Ordenar por').selectOption('name');
  await page.locator('.catalog .save-track').first().click();
  await page.reload();
  await page.getByRole('button', {name:'Favoritas', exact:true}).click();
  await expect(rows).toHaveCount(1);
  await expect(rows.first()).toContainText(song!);
  await page.locator('.catalog .save-track').click();
  await expect(rows).toHaveCount(0);
  await page.getByRole('button', {name:'Nueva transcripción'}).click();
  await page.getByRole('button', {name:'YouTube', exact:true}).click();
  await expect(page.locator('input[type=url]')).toBeVisible();
  await page.getByRole('button', {name:'Archivo de audio'}).click();
  await expect(page.locator('input[type=file]')).toHaveCount(1);
  await page.getByRole('button', {name:'Biblioteca', exact:true}).click();
  await expect(rows.first()).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(320);
});
