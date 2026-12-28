// "Try it with your own data": redaction, mapping, event builder and the panel, in a small DOM with fetch stubbed.
// Run: node --test tests/live.test.mjs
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
const plain = x => JSON.parse(JSON.stringify(x));
const sha = s => crypto.createHash('sha256').update(s, 'utf8').digest('hex');
const NOW = Math.floor(Date.now() / 1000);

const deal = () => ({
  subscriptionType: 'deal.propertyChange', eventId: 48213377, occurredAt: (NOW - 3600) * 1000, objectType: 'deal',
  properties: { dealname: 'Invisalign package', dealstage: 'closedwon', amount: '4,250.00', deal_currency_code: 'usd' },
  campaign: { name: 'Dec whitening' }, location: { name: 'Coastline Smile Studio' },
  associatedContact: { id: 90210, firstname: 'Maria', lastname: 'Okafor-Lindqvist', email: ' Maria.Okafor@Example.org ', phone: '(415) 555-0142', mobile: 4155550199, notes: 'Call me on 555-0100 or maria.alt@example.org',
    address: { street: '12 Example Ave', city: 'San Francisco', state: 'California', zip: '94103-2211', country: 'US' } },
  tracking: { fbclid: 'IwAR3demoMariaOk', _fbp: 'fb.1.1798500000000.9988776655', ip: '198.51.100.23', ipv6: '2001:db8::1', userAgent: 'Mozilla/5.0 (Macintosh) Safari/605.1.15',
    landingPage: 'https://coastline-smile.example/invisalign?utm_source=facebook&em=maria.okafor@example.org', comment_by: 'seen at 203.0.113.9' },
});
const PII = ['Maria', 'Okafor', 'Example.org', 'example.org', '555-0142', '4155550199', 'Example Ave', 'San Francisco', 'California', '94103', '198.51.100.23', '2001:db8::1', '203.0.113.9', 'IwAR3demoMariaOk', '9988776655', 'Mozilla'];

test('redaction: every personal value becomes a typed placeholder, keys and structure stay', () => {
  const { win } = loadPage(ROOT); const L = win.CAPILIVE;
  const r = L.redact(deal()), txt = JSON.stringify(r.redacted);
  for (const p of PII) assert.ok(!txt.includes(p), `leaked ${p}`);
  const R = plain(r.redacted);
  assert.equal(R.associatedContact.email, '<email>'); assert.equal(R.associatedContact.phone, '<phone>'); assert.equal(R.associatedContact.mobile, '<phone>');
  assert.equal(R.associatedContact.firstname, '<name>'); assert.equal(R.associatedContact.address.city, '<city>'); assert.equal(R.associatedContact.address.zip, '<zip>');
  assert.equal(R.associatedContact.address.country, 'US'); assert.equal(R.tracking.ip, '<ip>'); assert.equal(R.tracking.ipv6, '<ip>'); assert.equal(R.tracking.userAgent, '<user_agent>');
  assert.equal(R.tracking.fbclid, '<fbclid>'); assert.equal(R.tracking._fbp, '<fbp>'); assert.equal(R.associatedContact.notes, '<text>');
  assert.equal(R.tracking.landingPage, 'https://coastline-smile.example/invisalign?utm_source=<value>&em=<value>'); assert.equal(R.tracking.comment_by, 'seen at <ip>');
  // business names, ids, money and times are kept so the mapping can be judged
  assert.equal(R.campaign.name, 'Dec whitening'); assert.equal(R.location.name, 'Coastline Smile Studio'); assert.equal(R.properties.dealname, 'Invisalign package');
  assert.equal(R.properties.amount, '4,250.00'); assert.equal(R.associatedContact.id, 90210); assert.equal(R.occurredAt, (NOW - 3600) * 1000);
  assert.deepEqual(plain(L.leafPaths(r.redacted)), plain(L.leafPaths(deal())));
  assert.equal(L.getPath(deal(), 'associatedContact.address.city'), 'San Francisco'); assert.equal(L.getPath({ a: [{ b: 1 }, { b: 2 }] }, '$.a[*].b').length, 2);
});

test('the three page examples leak no personal value', () => {
  const { doc, win } = loadPage(ROOT);
  for (const opt of doc.querySelectorAll('#lv-ex option')) {
    doc.querySelector('#lv-ex').value = opt.value; doc.querySelector('#lv-example').click();
    const original = JSON.parse(doc.querySelector('#lv-in').value), sent = doc.querySelector('#lv-sent').textContent;
    const r = win.CAPILIVE.redact(original);
    for (const it of r.items) { const v = win.CAPILIVE.getPath(original, it.path); if (typeof v === 'string' && v.trim().length > 3) assert.ok(!sent.includes(v.trim()), `${opt.value}: ${it.path} leaked`); }
    assert.ok(!/@[a-z0-9-]+\.[a-z]{2,}/i.test(sent), `${opt.value}: email left`);
  }
});

test('validator port gives the same errors and warnings as the Python run', () => {
  const { win } = loadPage(ROOT);
  const now = Date.parse('2026-12-30T18:00:00Z') / 1000; let n = 0;
  for (const i of win.RUN.inspector.filter(x => x.capi)) {
    const v = win.CAPI.validate(i.capi.data[0], now);
    assert.deepEqual(plain(v.errors), plain(i.validation.errors), i.id); assert.deepEqual(plain(v.warnings), plain(i.validation.warnings), i.id); n++;
  }
  assert.ok(n >= 12);
});

test('builder: the demo GHL lead mapped offline hashes exactly like the Python pipeline', () => {
  const { win } = loadPage(ROOT); const L = win.CAPILIVE;
  const i = win.RUN.inspector.find(x => x.id === 'evt_1001_lead');
  const paths = L.leafPaths(L.redact(i.raw).redacted);
  const b = L.buildEvent(i.raw, L.heuristicMap(i.raw, paths), { nowUnix: Date.parse('2026-12-30T18:00:00Z') / 1000 });
  const py = i.capi.data[0];
  for (const k of ['em', 'ph', 'fn', 'ln', 'ct', 'st', 'zp', 'country', 'external_id']) assert.equal(b.event.user_data[k][0], py.user_data[k][0], k);
  for (const k of ['client_ip_address', 'client_user_agent', 'fbp']) assert.equal(b.event.user_data[k], py.user_data[k], k);
  assert.equal(b.event.event_time, py.event_time); assert.equal(b.event.event_id, py.event_id); assert.equal(b.event.event_name, 'Lead'); assert.equal(b.event.event_source_url, py.event_source_url);
});

test('builder: ms to s, text to number, currency, fbclid to fbc, full name split, URL cleaned, bad paths and old events caught', () => {
  const { win } = loadPage(ROOT); const L = win.CAPILIVE;
  const map = { event_name: 'Purchase', custom_event_name: null, action_source: 'system_generated', field_map: [
    { capi_field: 'event_time', source_path: 'occurredAt', transform: 'ms_to_s' }, { capi_field: 'value', source_path: 'properties.amount', transform: 'string_to_number' },
    { capi_field: 'currency', source_path: 'properties.deal_currency_code', transform: 'none' }, { capi_field: 'fbc', source_path: 'tracking.fbclid', transform: 'fbclid_to_fbc' },
    { capi_field: 'em', source_path: 'associatedContact.email', transform: 'none' }, { capi_field: 'fn', source_path: 'who', transform: 'full_name_first' }, { capi_field: 'ln', source_path: 'who', transform: 'full_name_last' },
    { capi_field: 'event_source_url', source_path: 'tracking.landingPage', transform: 'none' }, { capi_field: 'ph', source_path: 'nope.phone', transform: 'none' }] };
  const p = { ...deal(), who: 'José  Álvarez Ortiz' };
  const b = L.buildEvent(p, map, { nowUnix: NOW });
  const e = plain(b.event);
  assert.equal(e.event_time, NOW - 3600); assert.equal(e.custom_data.value, 4250); assert.equal(e.custom_data.currency, 'USD');
  assert.equal(e.user_data.fbc, `fb.1.${(NOW - 3600) * 1000}.IwAR3demoMariaOk`); assert.equal(e.user_data.em[0], sha('maria.okafor@example.org'));
  assert.equal(e.user_data.fn[0], sha('josé')); assert.equal(e.user_data.ln[0], sha('ortiz'));
  assert.equal(e.event_source_url, 'https://coastline-smile.example/invisalign?utm_source=facebook');
  assert.ok(b.problems.some(x => /nope\.phone not found/.test(x)));
  assert.equal(b.validation.errors.length, 0); assert.match(b.validation.warnings.join(' '), /no event_id/);
  assert.equal(b.url, 'https://graph.facebook.com/v22.0/<PIXEL_ID>/events'); assert.equal(b.body.test_event_code, 'TEST12345');
  const old = L.buildEvent({ ...p, occurredAt: (NOW - 9 * 86400) * 1000, properties: { amount: '10' } }, map, { nowUnix: NOW });
  assert.match(old.validation.errors.join(' '), /9 days old/); assert.match(old.validation.errors.join(' '), /Purchase requires custom_data\.currency/);
  const c = L.cleanMapping({ ...map, field_map: [...map.field_map, { capi_field: 'zp', source_path: 'made.up.path', transform: 'none' }] }, L.leafPaths(p));
  assert.ok(!c.mapping.field_map.some(m => m.source_path === 'made.up.path')); assert.equal(c.warnings.length, 2); // nope.phone and made.up.path
});

// ---------------- the panel in the page ----------------
const CLAUDE = { event_name: 'Purchase', custom_event_name: null, action_source: 'system_generated', explanation: 'A won deal with an amount: Purchase.',
  field_map: [{ capi_field: 'em', source_path: 'associatedContact.email', transform: 'none' }, { capi_field: 'ph', source_path: 'associatedContact.phone', transform: 'none' },
    { capi_field: 'event_time', source_path: 'occurredAt', transform: 'ms_to_s' }, { capi_field: 'value', source_path: 'properties.amount', transform: 'string_to_number' },
    { capi_field: 'currency', source_path: 'properties.deal_currency_code', transform: 'none' }, { capi_field: 'external_id', source_path: 'associatedContact.id', transform: 'none' },
    { capi_field: 'event_id', source_path: 'invented.event_id', transform: 'none' }],
  missing_recommended: ['event_id'], issues: [{ severity: 'high', text: 'occurredAt is in milliseconds.' }, { severity: 'medium', text: 'amount is text.' }] };

const runPanel = async doc => {
  doc.querySelector('#lv-example').click();
  doc.querySelector('#lv-run').click();
  for (let i = 0; i < 100 && !doc.querySelector('#lv-graph'); i++) await sleep(5);
};
function stubFetch(win, answer) {
  const calls = []; win.LIVE_AI_URL = 'https://gw.test';
  win.fetch = async (url, o) => { calls.push({ url, body: JSON.parse(o.body) }); const { status, json } = answer(url); return { ok: status < 400, status, json: async () => json }; };
  return calls;
}

test('panel offline: notice, key-name map, built event and Graph request, nothing fetched', async () => {
  const { doc, win, errors } = loadPage(ROOT);
  win.LIVE_AI_URL = ''; // the shipped live-config.js points at the real gateway
  let fetched = 0; win.fetch = async () => { fetched++; throw new Error('no'); };
  await runPanel(doc);
  assert.match(doc.querySelector('#lv-notice').textContent, /Live AI isn't connected on this copy\. Showing the offline engine instead\./);
  assert.match(doc.querySelector('#lv-map').textContent, /key-name rules/);
  assert.match(doc.querySelector('#lv-graph').textContent, /POST https:\/\/graph\.facebook\.com\/v22\.0\/000111222333444\/events[\s\S]*"event_name": "Purchase"[\s\S]*"value": 4250/);
  assert.match(doc.querySelector('#lv-out').textContent, /milliseconds converted to seconds/);
  assert.equal(fetched, 0); assert.deepEqual(errors.map(String), []);
});

test('panel live: only the redacted payload is sent, Claude map renders, event built from original values', async () => {
  const { doc, win, errors } = loadPage(ROOT);
  const calls = stubFetch(win, () => ({ status: 200, json: { output: CLAUDE, model: 'claude-opus-5-6', usage: { input_tokens: 1400, output_tokens: 500 }, cost_usd: 0.0156 } }));
  await runPanel(doc);
  assert.equal(calls.length, 1); assert.match(calls[0].url, /\/v1\/capi-map-payload$/);
  const sent = calls[0].body.payload_redacted;
  for (const p of ['Maria', 'Okafor', 'example.org', '555-0142', '198.51.100.23', 'San Francisco', 'IwAR3demoMariaOk']) assert.ok(!sent.includes(p), `sent ${p}`);
  assert.match(sent, /"<email>"/); assert.equal(sent, doc.querySelector('#lv-sent').textContent);
  assert.ok(calls[0].body.leaf_paths.includes('associatedContact.email'));
  const map = doc.querySelector('#lv-map').textContent;
  assert.match(map, /Mapping by Claude/); assert.match(map, /claude-opus-5-6 · \$0\.0156/); assert.match(map, /occurredAt is in milliseconds/);
  assert.match(map, /invented\.event_id" is not a path in this payload/);
  const ev = win.LIVEPANEL.state.last.built.event;
  assert.equal(ev.user_data.em[0], sha('maria.okafor@example.org')); assert.equal(ev.custom_data.value, 4250);
  assert.equal(doc.querySelector('#lv-notice').textContent, ''); assert.deepEqual(errors.map(String), []);
});

test('panel live with an error answer: message shown, offline map used', async () => {
  const { doc, win, errors } = loadPage(ROOT);
  stubFetch(win, () => ({ status: 400, json: { error: 'bad_input', message: 'The payload still contains an email address. Redact personal data before sending.' } }));
  await runPanel(doc);
  assert.match(doc.querySelector('#lv-notice').textContent, /still contains an email address[\s\S]*offline engine instead/);
  assert.match(doc.querySelector('#lv-map').textContent, /key-name rules/); assert.ok(doc.querySelector('#lv-graph'));
  assert.deepEqual(errors.map(String), []);
});

test('panel: invalid JSON and oversized input are handled without a call', async () => {
  const { doc, win, errors } = loadPage(ROOT);
  const calls = stubFetch(win, () => ({ status: 200, json: {} }));
  const box = doc.querySelector('#lv-in');
  box.value = '{"email": '; box.dispatchEvent(new win.Event('input'));
  assert.match(doc.querySelector('#lv-red-sum').textContent, /not valid JSON/);
  await win.LIVEPANEL.run(); assert.equal(calls.length, 0);
  box.value = JSON.stringify({ items: Array.from({ length: 400 }, (_, i) => ({ sku: 'SKU-' + i, qty: i })) });
  await win.LIVEPANEL.run();
  assert.match(doc.querySelector('#lv-notice').textContent, /accepts up to 8,000/); assert.equal(calls.length, 0);
  assert.deepEqual(errors.map(String), []);
});

test('guided demo plays to the end offline, including the live step', async () => {
  const { doc, errors } = loadPage(ROOT);
  doc.querySelector('.g-play').click();
  for (let i = 0; i < 400 && !/Done/.test(doc.querySelector('.g-bar small').textContent); i++) await sleep(25);
  assert.match(doc.querySelector('.g-bar small').textContent, /Done/);
  assert.ok(doc.querySelector('#lv-graph')); assert.deepEqual(errors.map(String), []);
});
