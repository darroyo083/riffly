import { test, expect } from '@playwright/test';

test('metal profile is optional, local-only and incompatible with other experiments', async ({page}) => {
  let profile='';
  await page.route('**/api/**', async route => {
    const path=new URL(route.request().url()).pathname;
    if (path.endsWith('/capabilities')) return route.fulfill({json:{transcriber:'remote',separator:null,isolated_stems:[],local_transcriber:'Dettato',precision_ready:true,metal_ready:true,local_models:[{id:'bs-roformer-6s',label:'BS',stems:['guitar'],device:'cuda'}]}});
    if (route.request().method()==='POST' && path.endsWith('/jobs')) {
      profile=route.request().postData()??'';
      return route.fulfill({status:422,json:{detail:'Mock submission'}});
    }
    return route.fulfill({json:[]});
  });
  await page.goto('/#new');
  const metal=page.getByLabel('Metal adaptado - Experimental');
  await expect(metal).not.toBeChecked();
  await page.getByLabel(/M.xima precisi.n/).check();
  await metal.check();
  await expect(page.getByLabel(/M.xima precisi.n/)).not.toBeChecked();
  await page.getByLabel('Archivo de audio').setInputFiles({name:'test.wav',mimeType:'audio/wav',buffer:Buffer.from('local fixture')});
  await page.getByRole('button',{name:'Crear tablatura'}).click();
  await expect.poll(()=>profile).toContain('name="profile"');
  expect(profile).toMatch(/name="profile"\r?\n\r?\nmetal/);
});
