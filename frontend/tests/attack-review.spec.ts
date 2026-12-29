import { expect,test } from '@playwright/test';

test('attack review compares current draft without saving and filters changes', async ({page})=>{
  const note={start:.1,end:.3,string:1,fret:2,bend:0,confidence:1};
  const job={id:'review-fixture',name:'Ejercicio.wav',status:'ready',created:1000,elapsed:1,track:'guitar',
    duration:4,bpm:120,revision:0,has_detections:true,score:{bpm:120,notes:[note]}};
  let saved=false;
  await page.route('**/api/**',route=>{
    const path=new URL(route.request().url()).pathname;
    if(route.request().method()==='PATCH') {saved=true;return route.fulfill({json:job});}
    if(path.endsWith('/attack-review')){
      expect(route.request().postDataJSON()).toEqual({revision:0,draft:job.score});
      return route.fulfill({json:{original_count:2,current_count:2,matched:1,added:1,omitted:1,shifted:1,
        changes:[{kind:'added',pitch:66,start:.1,end:.3},{kind:'omitted',pitch:64,start:.2,end:.4},{kind:'shifted',pitch:62,start:.4,end:.6,original_start:.37,delta_ms:30}]}});
    }
    return route.fulfill({json:path.endsWith('/jobs')?[job]:path.endsWith('/review-fixture')?job:[]});
  });
  await page.goto('/');
  await page.locator('.catalog .track').first().click();
  const panel=page.getByRole('region',{name:'Comparar ataques'});
  await panel.getByRole('button',{name:'Comparar con la detección original'}).click();
  await expect(panel.getByText('1 coincidencias',{exact:false})).toBeVisible();
  await expect(panel.getByRole('row')).toHaveCount(4);
  await panel.getByLabel('Filtrar cambios de notas').selectOption('omitted');
  await expect(panel.getByRole('row')).toHaveCount(2);
  await expect(panel.getByText('Omitida',{exact:true})).toBeVisible();
  expect(saved).toBe(false);
});
