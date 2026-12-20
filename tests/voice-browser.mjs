// Optional Chromium integration check. Serve only in-memory exercises and the static app.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
const { chromium } = createRequire(import.meta.url)('playwright');
const dir = new URL('../skills/series-english/assets/web/', import.meta.url);
const courses = ['Leaf', 'Rain'].map((term, i) => ({
  id: 'pond-' + i, series: 'Pond', seriesId: 'pond', title: term,
  season: 1, episode: i + 1, source: 'Original example',
  words: [{term, key:term.toLowerCase(), meaning:'示例', sentence:'A walk by the pond.',
    translation:'池边散步。', tip:'朗读单词', ipa:'', review:false}],
}));
const browser = await chromium.launch({executablePath:process.env.TEST_CHROMIUM || undefined});
try {
  for (const mode of ['denied','absent','voices','listener','utterance','start','stop']) {
    const page = await browser.newPage({viewport:{width:390,height:844}});
    const errors = [];
    page.setDefaultTimeout(4000);
    page.on('pageerror', e => errors.push(e.message));
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      const file = url.pathname.slice(1);
      if (url.origin !== 'http://127.0.0.1') return route.abort();
      if (file === 'catalog.json') return route.fulfill({json:{courses}});
      if (!['index.html','style.css','app.js','progress.js'].includes(file)) return route.abort();
      return route.fulfill({path:fileURLToPath(new URL(file,dir))});
    });
    await page.addInitScript(scenario => {
      const fail = () => { throw Error('Simulated speech failure'); };
      const synth = {
        getVoices: scenario==='voices' ? fail : () => [{lang:'en-US', name:'Test', voiceURI:'demo'}],
        addEventListener: scenario==='listener' ? fail : () => {},
        cancel: scenario==='stop' ? fail : () => {},
        speak: scenario==='start' ? fail : u => { window.lastUtterance = u; },
      };
      Object.defineProperty(window,'speechSynthesis',scenario==='denied' ?
        {get:fail} : {value:scenario==='absent' ? undefined : synth});
      window.SpeechSynthesisUtterance = scenario==='utterance' ? undefined : class {};
    }, mode);
    const element = id => page.locator('#'+id);
    await page.goto('http://127.0.0.1/index.html');
    await element('term').getByText('Leaf').waitFor();
    await element('auto').click();
    if (['listener','stop'].includes(mode)) assert.match(await element('auto').innerText(), /停止/);
    else assert.match(await element('auto').innerText(), /连续/);
    await element('course').selectOption('1');
    await page.evaluate(() => window.lastUtterance?.onend?.());
    assert.equal(await element('term').innerText(), 'Rain');
    assert.match(await element('auto').innerText(), /连续/);
    await element('hide').click();
    assert.match(await element('meaning').innerText(), /隐藏/);
    await element('review').click();
    assert.equal(await element('review').getAttribute('aria-pressed'), 'true');
    assert.deepEqual(errors, []);
    await page.close();
  }
  console.log('Seven simulated speech availability checks passed');
} finally { await browser.close(); }
