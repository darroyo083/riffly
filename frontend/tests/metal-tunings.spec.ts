import { test, expect } from '@playwright/test';
import { tuningPresets } from '../src/model';

test('lowered metal tunings retain the intended string intervals', () => {
  expect(tuningPresets.guitar.find(p=>p.name==='Drop A')?.pitches).toEqual([59,54,50,45,40,33]);
  expect(tuningPresets.guitar.find(p=>p.name==='Drop B')?.pitches).toEqual([61,56,52,47,42,35]);
  expect(tuningPresets.guitar.find(p=>p.name==='Drop C#')?.pitches).toEqual([63,58,54,49,44,37]);
});

test('deep drop preset produces a draft without saving the original', async ({page}) => {
  const id=process.env.RIFFLY_DEEP_TUNING_JOB;
  test.skip(!id,'Requires an explicitly supplied local ready job');
  const before=await (await page.request.get(`/api/jobs/${id}`)).json();
  await page.goto(`/#job=${id}`);
  await expect(page.getByRole('heading',{name:'Editar tablatura'})).toBeVisible();
  await page.getByLabel('Afinación',{exact:true}).selectOption({label:'Drop A'});
  await page.getByLabel('Notas de partida').selectOption('original');
  const response=page.waitForResponse(r=>r.url().endsWith(`/jobs/${id}/fingering`)&&r.request().method()==='POST');
  await page.getByRole('button',{name:'Regenerar digitación'}).click();
  const changed=await response; expect(changed.status()).toBe(200);
  expect((await changed.json()).fingering.tuning).toEqual([59,54,50,45,40,33]);
  const after=await (await page.request.get(`/api/jobs/${id}`)).json();
  expect(after.revision).toBe(before.revision);
  expect(after.score.fingering.tuning).toEqual(before.score.fingering.tuning);
});

test('grave register suggestion recovers omitted original attacks without saving', async ({page}) => {
  const id=process.env.RIFFLY_DEEP_TUNING_JOB;
  test.skip(!id,'Requires the supplied local ready job');
  const before=await (await page.request.get('/api/jobs/'+id)).json();
  const diagnostic=await (await page.request.get('/api/jobs/'+id+'/tuning-suggestions')).json();
  expect(diagnostic.low_register_pitch).toBe(33);
  await page.goto('/#job='+id);
  await expect(page.getByRole('heading',{name:'Editar tablatura'})).toBeVisible();
  await page.getByRole('button',{name:'Probar Drop A',exact:true}).click();
  await expect(page.getByLabel('Notas de partida')).toHaveValue('original');
  await expect(page.getByLabel('Afinación',{exact:true})).toHaveValue(String(tuningPresets.guitar.findIndex(p=>p.name==='Drop A')));
  const response=page.waitForResponse(r=>r.url().endsWith('/jobs/'+id+'/fingering')&&r.request().method()==='POST');
  await page.getByRole('button',{name:'Regenerar digitación'}).click();
  const changed=await response;expect(changed.status()).toBe(200);
  const draft=await changed.json();expect(draft.fingering.tuning).toEqual([59,54,50,45,40,33]);
  expect(draft.out_of_range_notes).toBeLessThan(before.score.out_of_range_notes);
  const after=await (await page.request.get('/api/jobs/'+id)).json();
  expect(after.revision).toBe(before.revision);expect(after.score.fingering.tuning).toEqual(before.score.fingering.tuning);
});
