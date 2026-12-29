import { expect, test } from '@playwright/test';
import { positions, withoutNote } from '../src/corrections';

const first = { start: 0, end: .5, string: 1, fret: 5, bend: 0, confidence: 1 };
const second = {...first, string: 2, fret: 7};
test('protects links, occupied strings and alternative tunings', () => {
  expect(positions([first, second], first, [63,58,54,49,44,39])).toEqual([
    {string: 3, fret: 14}, {string: 4, fret: 19}, {string: 5, fret: 24}
  ]);
  const linked = {...first, techniques: ['hammer_on' as const]};
  const next = {...first, start:.5, end:1, fret:7};
  expect(positions([linked,next],next,[64,59])).toEqual([]);
  expect(withoutNote([linked,next],next)[0].techniques).toEqual([]);
});

test('edit chord on sheet, undo, redo, persist', async ({page}) => {
  const job = {id:'sample', name:'Ejercicio.wav', status:'ready', created:1000, elapsed:3, track:'guitar',
    duration:4, bpm:120, revision:0, score:{bpm:120,notes:[first,second]},
    transcribed_by:'Dettato · YourMT3+ (descartado)', warning:'Cobertura insuficiente de YourMT3+'};
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname;
    const json = path.endsWith('/jobs') ? [job] : path.endsWith('/sample') ? job :
      path.endsWith('/score') ? {...job, revision:1, score:route.request().postDataJSON()} : [];
    return route.fulfill({json});
  });
  await page.goto('/');
  await page.locator('.catalog .track').first().click();
  await expect(page.getByText(/Cobertura insuficiente/)).toBeVisible();
  await page.getByText('Editar en tab').click();
  const number = (fret: number) => page.locator('.score-scroll svg text[style*="dominant-baseline: middle"]')
    .filter({hasText:new RegExp('^'+fret+'$')}).first();
  await expect(number(5)).toBeVisible();
  await number(5).scrollIntoViewIfNeeded();
  const box = (await number(5).boundingBox())!;
  await page.mouse.click(box.x + box.width/2, box.y + box.height/2);
  await page.getByLabel('Mover sin cambiar la altura').selectOption('3');
  await expect(number(14)).toBeVisible();
  await page.getByRole('button',{name:'Eliminar nota',exact:true}).click();
  await expect(number(14)).toHaveCount(0);
  await page.keyboard.press('Control+z');
  await expect(number(14)).toBeVisible();
  await page.getByText('Rehacer',{exact:true}).click();
  const save = page.waitForRequest(r => r.method()==='PATCH');
  await page.getByText('Guardar cambios',{exact:true}).click();
  expect((await save).postDataJSON().notes).toEqual([second]);
  await page.getByText('Deshacer',{exact:true}).click();
  await expect(number(14)).toBeVisible();
});
