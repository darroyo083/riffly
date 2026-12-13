import { test, expect } from '@playwright/test';
import { readFile } from 'node:fs/promises';

test('practice arrangements preserve the editable take and export the selected voice', async ({page},info) => {
  const song = process.env.RIFFLY_PRACTICE_TRACK;
  test.skip(!song, 'Requires a local guitar score in auto or solo mode');
  await page.goto('/');
  await page.getByRole('region',{name:'Historial'}).getByRole('button',{name:new RegExp(song!,'i')}).first().click();
  const panel = page.getByRole('region',{name:'Estudio de tablatura'});
  const selector = panel.getByLabel('Pista de tablatura');
  const original = await panel.locator('.workspace-meta').first().textContent();
  const ready = page.waitForResponse(r=>r.url().endsWith('/practice'));
  await selector.selectOption('review');
  const res = await ready;
  expect(res.ok()).toBeTruthy();
  const reviewed = await res.json();
  expect(await panel.locator('.workspace-meta').first().textContent()).toEqual(original);
  if (await selector.locator('option[value=classic]').count()) {
    const baseline = page.waitForResponse(r=>r.url().endsWith('/practice?timbre=false'));
    await selector.selectOption('classic');
    const prior = await (await baseline).json();
    await expect(selector).toHaveValue('classic');
    const attacks = (take: typeof prior) => take.notes.map((n: {start:number;end:number;string:number;fret:number}) =>
      [n.start,n.end,take.fingering.tuning[n.string-1]+n.fret]);
    expect(attacks(reviewed)).toEqual(attacks(prior));
    await selector.selectOption('review');
    await expect(selector).toHaveValue('review');
  }
  for(const view of ['review','lower','upper']) {
    await selector.selectOption(view);
    await expect(selector).toHaveValue(view);
    await expect(panel.locator('.score-scroll svg').first()).toBeVisible();
    await expect(panel.getByText('La exportación usa esta vista.', {exact:false})).toBeVisible();
    const meta = await panel.locator('.workspace-meta').first().textContent();
    console.log(view,meta);
    if(view==='review') expect(meta).toContain(String(reviewed.notes.length));
    for (const [label,ext,magic] of [['Guitar Pro','gp','PK'],['MIDI','mid','MThd']]) {
      const file = page.waitForEvent('download');
      await panel.getByRole('button',{name:label,exact:true}).click();
      const saved = info.outputPath(view+'.'+ext);
      await (await file).saveAs(saved);
      expect((await readFile(saved)).subarray(0,magic.length).toString()).toEqual(magic);
    }
  }
  await panel.getByRole('button',{name:'Reproducir',exact:true}).click();
  await expect.poll(()=>panel.locator('audio').evaluate(el=>(el as HTMLAudioElement).currentTime)).toBeGreaterThan(.1);
  await panel.getByRole('button',{name:'Pausar',exact:true}).click();
  await selector.selectOption('combined');
  await expect(panel.locator('.workspace-meta').first()).toHaveText(original!);
  await expect(panel.getByRole('button',{name:'Guardar',exact:true})).toBeDisabled();
});
