const test = require('node:test');
const assert = require('node:assert/strict');
const { openStore, parseProgress, mergePlan } = require('../skills/series-english/assets/web/progress.js');

const data = records => JSON.stringify({schemaVersion:1, records});
const state = (updatedAt, status = 'known') => ({
  updatedAt, status, due: updatedAt + 100, streak: status === 'known' ? 1 : 0,
});
const a = 'sample-s01e01::read', b = 'sample-s01e02::read', c = 'sample-s01e02::write';

function memory(records) {
  return {
    raw:data(records), writes:0,
    getItem(){ return this.raw; },
    setItem(key, raw) { this.writes++; this.raw = raw; },
  };
}

test('previewing a backup does not write changes or remove local-only progress', () => {
  const storage = memory({[a]:state(20),[c]:state(1)});
  const store = openStore(() => storage);
  const result = store.preview(data({[a]:state(40,'review'), [b]:state(30)}));
  assert.equal(result.added,1);
  assert.equal(result.updated,1);
  assert.equal(result.total,3);
  assert.equal(storage.writes,0);
  assert.equal(store.records[a].status,'known');
  assert.deepEqual(result.changes[0].before,state(20));
  assert.deepEqual(result.changes[0].after,state(40,'review'));
  store.apply(result);
  assert.equal(storage.writes,1);
  assert.equal(store.records[a].status,'review');
  assert.deepEqual(store.records[c],state(1));
  assert.equal(openStore(() => storage).records[b].status,'known');
});

test('keep newer local records and resolve equal timestamps in favor of this browser', () => {
  const old = {[a]:state(40),[b]:state(30),[c]:state(1)};
  const incoming = {[a]:state(30,'review'),[b]:state(30,'review'),[c]:state(1)};
  const result = mergePlan(old,incoming);
  assert.equal(result.kept,2);
  assert.equal(result.unchanged,1);
  assert.equal(result.updated,0);
  assert.equal(result.changes.length,2);
  assert.deepEqual({...result.next},old);
});

test('add-only mode never replaces a local answer, even if the file is newer', () => {
  const storage = memory({[a]:state(3)});
  const store = openStore(() => storage);
  const plan = store.preview(data({[a]:state(10,'review'),[b]:state(1)}),true);
  assert.equal(plan.kept,1);
  assert.equal(plan.added,1);
  store.apply(plan);
  assert.equal(store.records[a].status,'known');
  assert.equal(store.records[b].updatedAt,1);
});

test('invalid late rows fail the whole restore without leaking the input', () => {
  const storage = memory({[a]:state(1)}), store = openStore(() => storage);
  const raw = storage.raw;
  for(const text of ['{bad-input', 'null', '{"schemaVersion":2,"records":{}}',
    data({[a]:state(5),[b]:{...state(3),due:-1}}),
    data({[a]:state(5),[b]:{...state(3),streak:101}}),
    data({'::bad-input':state(4)})]) {
    assert.throws(() => store.preview(text), e => !e.message.includes('bad-input'));
  }
  assert.equal(storage.raw,raw);
  assert.equal(store.records[a].updatedAt,1);
  assert.equal(storage.writes,0);
  assert.equal(Object.getPrototypeOf(parseProgress(data({}))),null);
});

test('quota failure rolls back the visible and persisted state and allows retry', () => {
  const storage = memory({[a]:state(1)}), store = openStore(() => storage);
  const plan = store.preview(data({[a]:state(5,'review')}));
  const raw = storage.raw, write = storage.setItem;
  storage.setItem = () => {throw new Error('disk full')};
  assert.throws(() => store.apply(plan),/保存/);
  assert.equal(storage.raw,raw);
  assert.equal(store.records[a].status,'known');
  storage.setItem = write;
  store.apply(plan);
  assert.equal(store.records[a].status,'review');
});

test('a stale preview cannot discard changes from this tab or another tab', () => {
  const storage = memory({[a]:state(1)}), store = openStore(() => storage);
  const plan = store.preview(data({[a]:state(5)}));
  store.mark(c,state(7));
  assert.throws(()=>store.apply(plan),/变化/);
  const fresh = store.preview(data({[a]:state(5)}));
  storage.raw = data({[a]:state(8)});
  assert.throws(()=>store.apply(fresh),/变化/);
  assert.equal(JSON.parse(storage.raw).records[a].updatedAt,8);
  assert.equal(store.records[a].updatedAt,1);
});

test('unreadable local data stays intact, and unsaved practice remains exportable', () => {
  const storage = memory({}); storage.raw = '{';
  for(const read of [()=>storage,()=>{throw new Error('blocked')}]) {
    const store = openStore(read);
    assert.equal(store.readable,false);
    assert.equal(store.mark(b,state(10)),false);
    assert.equal(store.records[b].updatedAt,10);
    assert.throws(()=>store.apply(store.preview(data({[a]:state(7)}))),/读取/);
  }
  assert.equal(storage.raw,'{');
});

test('a second import with no changes does not rewrite the saved file', () => {
  const storage = memory({[a]:state(5)});
  const store = openStore(()=>storage);
  const result = store.preview(storage.raw);
  store.apply(result);
  assert.equal(storage.writes,0);
});

test('review navigation visits later due words and wraps across courses',()=>{
 const {nextDue}=require('../skills/series-english/assets/web/progress.js');
 const due=[{ci:0,wi:1},{ci:0,wi:2},{ci:1,wi:1}];
 assert.equal(nextDue(due,0,0),due[0]);
 assert.equal(nextDue(due,0,1),due[1]);
 assert.equal(nextDue(due,0,2),due[2]);
 assert.equal(nextDue(due,1,1),due[0]);
 assert.equal(nextDue([],1,1),null);
});

test('episode-scoped restore skips other episodes even if their terms match',()=>{
  const storage=memory({[a]:state(1)});
  const store=openStore(()=>storage);
  const raw=data({[a]:state(2,'review'),[b]:state(3),[c]:state(3)});
  const filtered=store.preview(raw,false,new Set([b]));
  assert.equal(filtered.skipped,2);
  assert.equal(filtered.added,1);
  store.apply(filtered);
  assert.equal(store.records[a].status,'known');
  assert.ok(store.records[b]);
  assert.equal(store.records[c],undefined);
  assert.equal(store.preview(raw,false).skipped,0);
});

test('a full library can update an existing card without writing an unreadable extra row', () => {
  const rows = {};
  for (let i = 0; i < 50000; i++) rows['demo::' + i] = state(1);
  const storage = memory(rows), store = openStore(() => storage);
  const before = store.records;
  assert.throws(() => store.mark(a, state(4)), /50000/);
  assert.equal(storage.writes, 0);
  assert.equal(store.records, before);
  assert.equal(store.mark('demo::0', state(9)), true);
  assert.equal(openStore(() => storage).records['demo::0'].updatedAt, 9);
});

test('new marks and imports use the same Unicode and record checks', () => {
  const storage = memory({}), store = openStore(() => storage);
  const key = 'demo::' + '🌱'.repeat(594);
  assert.ok(store.mark(key, state(4)));
  const before = storage.raw;
  assert.deepEqual(openStore(() => storage).records[key], state(4));
  for (const [id, row] of [[key+'x', state(7)], [a, {...state(2), due:-1}], ['::empty', state(6)]]) {
    assert.throws(() => store.mark(id, row));
    assert.throws(() => parseProgress(data({[id]:row})));
    assert.equal(storage.raw, before);
    assert.deepEqual(Object.keys(store.records), [key]);
  }
});

test('two valid UTF-8 backups that exceed the combined byte limit cannot replace the original', () => {
  const left = {}, right = {}, stem = '芽'.repeat(580);
  for (let i=0; i<3000; i++) {
    left['a::'+stem+i] = state(1);
    right['b::'+stem+i] = state(2);
  }
  const storage = memory(left), store = openStore(() => storage);
  const plan = store.preview(data(right));
  assert.match(plan.capacityError, /10 MB/);
  assert.throws(() => store.apply(plan), /10 MB/);
  assert.equal(storage.writes, 0);
  assert.equal(store.records, plan.base);
});

test('duplicate progress keys, escaped field names and nested collisions never enter a restore plan', () => {
  const original = memory({[a]:state(1)});
  const store = openStore(() => original);
  const row = JSON.stringify(state(4));
  const raw = original.raw;
  for (const text of [
    '{"schemaVersion":1,"records":{},"records":{}}',
    `{"schemaVersion":1,"records":{"hidden::leaf":${row},"hidden::le\\u0061f":${row}}}`,
    String.raw`{"schemaVersion":1,"records":{"hidden::leaf":{"status":"known","due":2,"updatedAt":1,"streak":1,"d\u0075e":5}}}`,
    '{"schemaVersion":1,"records":{},"extra":[{"hidden":0,"hidden":1}]}',
  ]) {
    assert.throws(() => store.preview(text, false, new Set([a])),
      error => /重复/.test(error.message) && !error.message.includes('hidden'));
    assert.equal(original.raw, raw);
    assert.equal(original.writes, 0);
  }
});

test('an ambiguous saved session cannot be overwritten by a later mark', () => {
  const original = memory({});
  const prior = original.raw = '{"schemaVersion":1,"schemaVersion":1,"records":{}}';
  const store = openStore(() => original);
  assert.equal(store.readable, false);
  assert.equal(store.mark(a, state(2)), false);
  assert.equal(original.raw, prior);
  assert.equal(original.writes, 0);
  assert.deepEqual(store.records[a], state(2));
});

test('punctuation inside strings and identical keys in separate objects are valid', () => {
  const name = 'garden::"last": {leaf} \\ path';
  const rows = {[name]:state(5), [b]:state(4)};
  const packet = {schemaVersion:1, records:rows, notes:[{name:'"a":0'}, {name:'{}'}]};
  const restored = parseProgress('\ufeff' + JSON.stringify(packet, null, 2));
  assert.deepEqual({...restored}, rows);
});

const {parseCourses} = require('../skills/series-english/assets/web/progress.js');
const episode = (seriesId,season,number) => ({
  seriesId, season, episode:number, id:[seriesId,season,number].join('-'), words:[{key:'leaf'}],
});
test('course order is stable across reverse imports and identical terms in other shows',()=>{
  const rows=[episode('pond',2,1),episode('kite',1,1),episode('pond',1,10),episode('pond',1,2)];
  const items=parseCourses('\uFEFF'+JSON.stringify({courses:rows}));
  assert.deepEqual(items.map(item=>item.id),['pond-1-2','pond-1-10','pond-2-1','kite-1-1']);
  assert.deepEqual(parseCourses('{"courses":[]}'),[]);
});
test('invalid catalogs cannot alias stored progress or leak titles in diagnostics',()=>{
  const good=episode('hidden-example',1,1);
  const bad=[
    [good,good],
    [{...good, words:[{key:'leaf'},{key:'leaf'}]}],
    [{...good, words:[]}], [{...good, words:[null]}], [{...good, words:[{key:'x'.repeat(600)}]}],
    [{...good, season:0}], [{...good, episode:'1'}], [{...good,id:'part::part'}], [null],
  ];
  for(const courses of bad){
    assert.throws(()=>parseCourses(JSON.stringify({courses})),error=>!error.message.includes('hidden-example'));
  }
  assert.throws(()=>parseCourses('{"courses":[],"courses":[]}'), /重复/);
  assert.throws(()=>parseCourses('{"courses":false}'), /结构/);
});

test('a valid backup can be narrowed to one episode without relaxing the storage limit', () => {
  const rows = {};
  for (let i=0; i<49999; i++) rows['pond::'+i] = state(1);
  const storage = memory(rows), store = openStore(() => storage);
  const raw = data({[a]:state(3), [b]:state(4)});
  const full = store.preview(raw);
  assert.equal(full.total,50001);
  assert.match(full.capacityError,/50000/);
  assert.throws(()=>store.apply({...full,capacityError:''}), /50000/);
  assert.equal(storage.writes,0);
  const single = store.preview(raw,false,new Set([a]));
  assert.equal(single.total,50000);
  assert.equal(single.capacityError,'');
  assert.equal(single.skipped,1);
  store.apply(single);
  const saved = openStore(()=>storage).records;
  assert.equal(Object.keys(saved).length,50000);
  assert.deepEqual(saved[a],state(3));
  assert.equal(saved[b],undefined);
  assert.equal(storage.writes,1);
});
