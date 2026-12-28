// Loads index.html with its real scripts in a tiny DOM:  node --test tests/page.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import crypto from 'node:crypto';

const require = createRequire(import.meta.url);
const { loadPage } = require('./dom-shim.js');
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const sleep = ms => new Promise(ok => setTimeout(ok, ms));

test('page loads without errors and renders every section', () => {
  const { doc, errors } = loadPage(ROOT);
  assert.deepEqual(errors.map(String), []);
  assert.ok(doc.querySelectorAll('#pick button').length >= 15);
  assert.match(doc.querySelector('#capi').textContent, /graph\.facebook\.com\/v22\.0\/000111222333444\/events/);
  assert.ok(doc.querySelectorAll('#doctor tr').length > 10);
  assert.match(doc.querySelector('#ft').textContent, /Meta ads/);
});

test('browser engine hashes and normalizes exactly like the Python pipeline', () => {
  const { win } = loadPage(ROOT);
  const { CAPI, RUN } = win;
  for (const s of ['', 'abc', 'john.doe@example.com', 'josé', 'x'.repeat(200)])
    assert.equal(CAPI.sha256(s), crypto.createHash('sha256').update(s, 'utf8').digest('hex'));
  const src = { em: 'email', ph: 'phone', fn: 'first_name', ln: 'last_name', ct: 'city', st: 'state', zp: 'postal_code', country: 'country' };
  let checked = 0;
  for (const i of RUN.inspector.filter(x => x.normalized)) {
    for (const [k, f] of Object.entries(src)) {
      assert.equal(CAPI.N[k](i.raw.contact[f]) ?? null, i.normalized[k] ?? null, `${i.id} ${k}`);
      if (i.normalized[k]) assert.equal(CAPI.sha256(i.normalized[k]), i.capi.data[0].user_data[k][0]);
      checked++;
    }
    assert.equal(CAPI.score(i.capi.data[0].user_data).score, i.validation.match.score, i.id);
  }
  assert.ok(checked > 80);
});

test('try-your-own box and replay button work', () => {
  const { doc, win, errors } = loadPage(ROOT);
  const em = doc.querySelector('#t-em'); em.value = ' Jane.Smith@Example.COM '; em.dispatchEvent(new win.Event('input'));
  assert.match(doc.querySelector('#t-out').textContent, /jane\.smith@example\.com/);
  doc.querySelector('#replay').click();
  assert.match(doc.querySelector('#dlq').textContent, /2 sent, 2 still open/);
  assert.deepEqual(errors.map(String), []);
});

test('guided demo plays through all steps', async () => {
  const { doc, errors } = loadPage(ROOT);
  doc.querySelector('.g-play').click();
  for (let i = 0; i < 200 && !/Done/.test(doc.querySelector('.g-bar small').textContent); i++) await sleep(25);
  assert.match(doc.querySelector('.g-bar small').textContent, /Done/);
  assert.match(doc.querySelector('#dlq').textContent, /replayed, sent/);
  assert.deepEqual(errors.map(String), []);
});
