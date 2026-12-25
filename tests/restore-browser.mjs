// Run with an optional Playwright installation. All courses and backups are fictional.
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';

const { chromium } = createRequire(import.meta.url)('playwright');
const dir = new URL('../skills/series-english/assets/web/', import.meta.url);
const courses = [2,1].map(episode => ({
  id:'pond-s01e0'+episode, series:'池塘', seriesId:'pond', title:'雨后', season:1, episode,
  source:'Example',
  words:[{key:'leaf', term:'leaf', meaning:'叶片', sentence:'A leaf floats on the pond.',
    translation:'池上漂着一片叶子。', ipa:'', tip:'读出元音', review:false}],
}));
const value = {status:'review', streak:0, due:1, updatedAt:2};
const records = Object.fromEntries(courses.map(c => [c.id+'::leaf', value]));
const buffer = Buffer.from(JSON.stringify({schemaVersion:1, records}));
const browser = await chromium.launch({executablePath:process.env.TEST_CHROMIUM || undefined});
try {
  for (const width of [390,1280]) {
    const page = await browser.newPage({viewport:{width, height:820}});
    page.setDefaultTimeout(4500);
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    let rows = courses;
    await page.route('**/*', route => {
      const url = new URL(route.request().url()), name = url.pathname.slice(1);
      if (url.origin !== 'http://127.0.0.1') return route.abort();
      if (name === 'catalog.json') return route.fulfill({json:{schemaVersion:1, courses:rows}});
      if (!['index.html','style.css','app.js','progress.js'].includes(name)) return route.abort();
      return route.fulfill({path:fileURLToPath(new URL(name,dir))});
    });
    await page.addInitScript(() => {
      const read = File.prototype.arrayBuffer;
      File.prototype.arrayBuffer = function(){
        if (this.name !== 'slow.json') return read.call(this);
        return new Promise(resolve => { window.finishRead = () => resolve(read.call(this)); });
      };
    });
    const el = id => page.locator('#'+id);
    const open = name => el('import').setInputFiles({name,mimeType:'application/json',buffer});
    const saved = () => page.evaluate(() => localStorage.getItem('series-english-progress-v1'));
    await page.goto('http://127.0.0.1/index.html');
    await el('term').getByText('leaf').waitFor();
    assert.match(await el('eyebrow').innerText(), /S01 E01/);
    await open('slow.json');
    await el('course').selectOption('1');
    await page.evaluate(() => window.finishRead());
    await el('restore-note').getByText(/重新选择/).waitFor();
    assert.equal(await el('restore-dialog').isVisible(),false);
    assert.equal(await saved(),null);
    await open('session.json');
    await el('restore-dialog').waitFor();
    assert.match(await el('restore-scope').innerText(), /S01E02/);
    const titles = await page.locator('#restore-changes strong').allTextContents();
    assert.equal(titles.length,2);
    assert.ok(titles.some(t=>t.includes('S01E01')) && titles.some(t=>t.includes('S01E02')));
    await el('only-here').check();
    assert.match(await el('restore-counts').innerText(), /范围外跳过 1/);
    await el('restore-confirm').click();
    assert.deepEqual(JSON.parse(await saved()).records, {'pond-s01e02::leaf':value});
    await open('slow.json');
    await el('known').click();
    const latest = await saved();
    await page.evaluate(() => window.finishRead());
    await el('restore-note').getByText(/重新选择/).waitFor();
    assert.equal(await el('restore-dialog').isVisible(),false);
    assert.equal(await saved(),latest);
    rows = [courses[0],courses[0]];
    await page.reload();
    await el('error').getByText(/重复/).waitFor();
    assert.ok(await el('known').isDisabled());
    assert.equal(await saved(),latest);
    assert.deepEqual(errors,[]);
    await page.close();
  }
  console.log('Episode order, selective restore, stale reads and duplicate IDs passed');
} finally { await browser.close(); }
