const {webkit, chromium} = require('../frontend/node_modules/playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const production = process.argv.includes('--live');
const folder = path.resolve(__dirname, '../.lab/viewer/dist');
const origin = production ? new URL(process.env.VIEWER_URL).origin : 'http://localhost:9009';

async function test(engine, width) {
  const browser = await engine.launch();
  try {
    const p = await browser.newPage({viewport: {width, height: 844}, isMobile:true, hasTouch:true});
    if (production) {
      assert(origin.startsWith('https://') && process.env.VIEWER_USER && process.env.VIEWER_PASSWORD_FILE);
      const password = fs.readFileSync(process.env.VIEWER_PASSWORD_FILE,'utf8');
      const authorization = 'Basic ' + Buffer.from(process.env.VIEWER_USER + ':' + password).toString('base64');
      await p.route('**/*', route => {
        if (new URL(route.request().url()).origin !== origin) return route.abort();
        return route.continue({headers: {...route.request().headers(), authorization}});
      });
    }
    if (!production) await p.route('**/*', route => {
      const file = new URL(route.request().url()).pathname;
      return route.fulfill({path:path.join(folder, file === '/' ? 'index.html' : file)});
    });
    const errors=[];
    p.on('pageerror', e => {errors.push(e.message);console.log(e.message.slice(0,100))});
    // Measure the actual output signal immediately before the audio destination.
    await p.addInitScript(() => {
      if (!window.AudioNode) return;
      window.peak = 0;
      const connect = AudioNode.prototype.connect;
      AudioNode.prototype.connect = function(target,...args) {
        if (target === this.context.destination) {
          const analyser = this.context.createAnalyser();
          connect.call(this,analyser);
          const data = new Float32Array(2048);
          setInterval(() => {
            analyser.getFloatTimeDomainData(data);
            window.peak = Math.max(window.peak,Math.max(...data));
          },30);
        }
        return connect.call(this,target,...args);
      };
    });
    await p.goto(origin);
    await p.waitForSelector('.attack span');
    const count = await p.locator('.attack span').count();
    const label = await p.locator('.library option:checked').innerText();
    assert(label.includes(count+' notas'));
    const first = p.locator('.attack').filter({has:p.locator('span')}).first();
    await first.tap();
    if (!(await p.evaluate(() => !!window.AudioContext))) {
      assert.equal(engine.name(),'webkit');
      assert(Number(await p.locator('input[type=range]').inputValue()) > 0);
      assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      await p.screenshot({path:path.join(folder,'..',engine.name()+width+'.png')});
      console.log('WebKit: layout and tap verified, no Web Audio in this build', count);
      return;
    }
    await p.getByLabel('Reproducir').tap();
    await p.waitForFunction(()=>window.peak > .001 && Number(document.querySelector('input[type=range]').value)>4.4,null,{timeout:8000});
    await p.getByLabel('Pausar').tap();
    const range = p.getByLabel('Posición');
    const paused = Number(await range.inputValue());
    await p.waitForTimeout(300);
    assert.equal(Number(await range.inputValue()),paused);
    console.log(engine.name(),width,count,'peak',await p.evaluate(()=>window.peak),'paused',paused);
    await p.evaluate(()=>window.scrollTo(0,document.querySelectorAll('.tab-line')[2].getBoundingClientRect().top+scrollY-110));
    await p.screenshot({path:path.join(folder,'..',engine.name()+width+'.png')});
    await p.getByLabel('Velocidad').selectOption('0.5');
    await p.getByLabel('Reproducir').tap();
    await p.waitForFunction(t=>Number(document.querySelector('input[type=range]').value)>t+.25,paused);
    await p.getByLabel('Pausar').tap();
    await p.getByLabel('Volver al inicio').tap();
    assert.equal(Number(await range.inputValue()),0);
    for(const z of ['1.5','0.75','1']) {
      await p.getByLabel('Zoom').selectOption(z);
      await p.waitForTimeout(180);
      assert.equal(await p.locator('.attack span').count(),count);
      assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    }
    await p.getByLabel('Vista').selectOption('detail');
    await p.waitForSelector('.score-scroll svg path');
    assert.deepEqual(errors,[]);
  } finally {await browser.close()}
}
(async()=>{await test(webkit,390);await test(chromium,390);await test(chromium,320)})().catch(e=>{console.error(e.message.slice(0,400));process.exitCode=1});
