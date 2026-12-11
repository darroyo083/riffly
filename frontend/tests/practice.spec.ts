import { expect, test } from '@playwright/test';

const name = process.env.RIFFLY_PRACTICE_TRACK;

test('real score supports practice controls, note seeking and a single scroll surface', async ({ page }, info) => {
  test.skip(!name, 'Requires a real transcription already present in the local history.');
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto('/');
  await page.getByRole('region', { name: 'Historial' }).getByRole('button', { name: new RegExp(name!, 'i') }).first().click();
  const workspace = page.getByRole('region', { name: 'Estudio de tablatura' });
  const sheet = workspace.locator('.score-scroll');
  const media = workspace.locator('audio');
  const clock = () => media.evaluate(audio => (audio as HTMLAudioElement).currentTime);
  const follow = workspace.getByRole('checkbox', { name: 'Seguir cursor' });
  const tabNumbers = sheet.locator('svg text[style*="dominant-baseline: middle"]').filter({ hasText: /^[0-9]{1,2}$/ });

  await expect(workspace.getByRole('combobox', { name: 'Notación' })).toHaveValue('practice');
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeLessThan(12);
  await expect(follow).toBeChecked();
  await sheet.evaluate(el => window.scrollBy(0, el.getBoundingClientRect().top - 180));
  await expect(tabNumbers.first()).toBeVisible();
  await expect.poll(() => sheet.evaluate(el => getComputedStyle(el).overflowY)).toBe('visible');
  await page.screenshot({ path: info.outputPath('practica-1440.png') });

  const fontSize = () => tabNumbers.first().evaluate(el => Number.parseFloat(getComputedStyle(el).fontSize));
  const initialFont = await fontSize();
  await workspace.getByRole('combobox', { name: 'Zoom' }).selectOption('1.4');
  await expect.poll(fontSize).toBeGreaterThan(initialFont);
  await workspace.getByRole('combobox', { name: 'Notación' }).selectOption('precise');
  await expect(tabNumbers.first()).toBeVisible();
  await workspace.getByRole('combobox', { name: 'Notación' }).selectOption('practice');
  await workspace.getByRole('combobox', { name: 'Zoom' }).selectOption('1.05');

  await sheet.evaluate(el => window.scrollBy(0, el.getBoundingClientRect().top - 180));
  const point = await tabNumbers.first().evaluate(el => {
    const bounds = el.getBoundingClientRect();
    return { x: bounds.x + bounds.width / 2, y: bounds.y + bounds.height / 2 };
  });
  await page.mouse.click(point.x, point.y);
  await expect(workspace.getByRole('button', { name: 'Pausar' })).toBeVisible();
  await expect.poll(clock).toBeGreaterThan(1);
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
  await page.keyboard.press('Space');
  await expect(workspace.getByRole('button', { name: 'Reproducir' })).toBeVisible();
  const clickedTime = await clock();
  await page.keyboard.press('ArrowRight');
  await expect.poll(clock).toBeCloseTo(clickedTime + 5, 1);
  await page.keyboard.press('ArrowLeft');
  await expect.poll(clock).toBeCloseTo(clickedTime, 1);
  await page.keyboard.press('ArrowUp');
  await expect(workspace.getByRole('combobox', { name: 'Velocidad' })).toHaveValue('1.25');
  await page.keyboard.press('ArrowDown');
  await expect(workspace.getByRole('combobox', { name: 'Velocidad' })).toHaveValue('1');
  await page.keyboard.press('l');
  const loop = workspace.getByRole('button', { name: 'Repetir', exact: true });
  await expect(loop).toHaveAttribute('aria-pressed', 'true');
  await workspace.getByLabel('Desde (s)').focus();
  await page.keyboard.press('l');
  await expect(loop).toHaveAttribute('aria-pressed', 'true');
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
  await page.keyboard.press('l');
  await expect(loop).toHaveAttribute('aria-pressed', 'false');

  await page.keyboard.press('f');
  await expect(workspace.getByRole('button', { name: 'Salir de pantalla completa' })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(workspace.getByRole('button', { name: 'Pantalla completa', exact: true })).toBeVisible();
  await workspace.getByRole('button', { name: 'Ocultar editor' }).click();
  await expect(workspace.getByRole('heading', { name: 'Editar tablatura' })).toBeHidden();

  await media.evaluate(async audio => {
    const player = audio as HTMLAudioElement;
    player.currentTime = 90;
    await player.play();
  });
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(1100);
  await expect.poll(() => workspace.locator('.practice-toolbar').evaluate(el => el.getBoundingClientRect().top)).toBeLessThan(12);
  await workspace.getByRole('button', { name: 'Pausar' }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.evaluate(() => window.scrollTo(0, 0));
  await sheet.evaluate(el => window.scrollBy(0, el.getBoundingClientRect().top - 235));
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await expect(tabNumbers.first()).toBeVisible();
  await page.screenshot({ path: info.outputPath('practica-390.png') });

  await page.setViewportSize({ width: 320, height: 900 });
  await workspace.getByRole('combobox', { name: 'Zoom' }).selectOption('1.65');
  await sheet.evaluate(el => window.scrollBy(0, el.getBoundingClientRect().top + 420));
  await expect.poll(fontSize).toBeGreaterThan(initialFont);
  const toolbar = workspace.locator('.practice-toolbar');
  await expect.poll(() => toolbar.evaluate(el => el.getBoundingClientRect().height)).toBeLessThan(315);
  await expect.poll(() => sheet.evaluate(el => el.scrollWidth - el.clientWidth)).toBeGreaterThan(300);
  await tabNumbers.first().evaluate(el => {
    const toolbarBottom = document.querySelector('.practice-toolbar')!.getBoundingClientRect().bottom;
    window.scrollBy(0, el.getBoundingClientRect().top - toolbarBottom - 25);
  });
  const numberIsVisible = await tabNumbers.first().evaluate(el => {
    const digit = el.getBoundingClientRect();
    const svg = el.closest('svg')!.getBoundingClientRect();
    const toolbar = document.querySelector('.practice-toolbar')!.getBoundingClientRect();
    return digit.top >= Math.max(svg.top, toolbar.bottom) && digit.bottom <= Math.min(svg.bottom, innerHeight);
  });
  expect(numberIsVisible).toBe(true);
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  await page.screenshot({ path: info.outputPath('practica-320-zoom.png') });
});

for (const [width, zoom] of [[1440, '1.05'], [390, '1.05'], [320, '1.65']] as const) {
  test(`all fret numbers fit inside their system at ${width}px`, async ({ page }) => {
    test.skip(!name, 'Requires a real transcription already present in the local history.');
    test.setTimeout(90_000);
    await page.setViewportSize({ width, height: 960 });
    await page.goto('/');
    const loaded = page.waitForResponse(response => /\/api\/jobs\/[0-9a-f-]{36}$/.test(response.url()));
    await page.getByRole('region', { name: 'Historial' }).getByRole('button', { name: new RegExp(name!, 'i') }).first().click();
    const job = await (await loaded).json();
    await page.getByRole('combobox', { name: 'Zoom' }).selectOption(zoom);
    const score = page.locator('.at-surface');
    await expect(score).toBeVisible();
    const checked = await score.evaluate(async surface => {
      let rendered = 0;
      let fretNumbers = 0;
      let clipped = 0;
      for (const block of [...surface.children]) {
        if (!block.querySelector('svg')) {
          window.scrollBy(0, block.getBoundingClientRect().top - 380);
          for (let frame = 0; frame < 20 && !block.querySelector('svg'); frame++) {
            await new Promise(resolve => requestAnimationFrame(resolve));
          }
        }
        if (!block.querySelector('svg')) continue;
        rendered++;
        const numbers = block.querySelectorAll('svg text[style*="dominant-baseline: middle"]');
        for (const number of numbers) {
          if (!/^[0-9]{1,2}$/.test(number.textContent ?? '')) continue;
          fretNumbers++;
          const digit = number.getBoundingClientRect();
          const system = number.closest('svg')!.getBoundingClientRect();
          if (digit.top < system.top - 1 || digit.bottom > system.bottom + 1 ||
              digit.left < system.left - 1 || digit.right > system.right + 1) clipped++;
        }
      }
      return { total: surface.children.length, rendered, fretNumbers, clipped,
        overflow: document.documentElement.scrollWidth - innerWidth };
    });
    expect(checked.rendered).toBe(checked.total);
    expect(checked.fretNumbers).toBe(job.score.notes.length);
    expect(checked.clipped).toBe(0);
    expect(checked.overflow).toBe(0);
  });
}
