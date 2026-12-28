// "Try it with your own data" engine: redact a pasted CRM/webhook payload before anything leaves the browser,
// list its paths, map it to CAPI fields offline (key-name rules) when Claude is not connected, then build the
// real CAPI event from the ORIGINAL local values with the same normalization + SHA-256 as engine.js (CAPI.N,
// CAPI.sha256) and validate it with the ported validator (CAPI.validate). Pure functions, no DOM.
(function (root) {
'use strict';
const C = () => root.CAPI;

const EMAIL_RX = /[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}/g;
const IPV4_RX = /\b(?:25[0-5]|2[0-4]\d|1?\d?\d)(?:\.(?:25[0-5]|2[0-4]\d|1?\d?\d)){3}\b/g;
const IPV6_RX = /^(?:[0-9a-f]{0,4}:){2,7}[0-9a-f]{0,4}$/i;
const NON_PERSON_PARENT = /campaign|form|pipeline|stage|product|item|offer|location|company|business|calendar|event|^ad|adset|source|page|tag|list|workflow|service|plan|deal|opportunit|account|owner_team|utm/i;
const META_STD = ['Lead', 'Schedule', 'Purchase', 'CompleteRegistration', 'Contact', 'SubmitApplication', 'InitiateCheckout', 'AddPaymentInfo', 'AddToCart', 'ViewContent', 'Subscribe', 'StartTrial', 'FindLocation', 'Donate', 'Search', 'AddToWishlist', 'CustomizeProduct'];
const HASHED = ['em', 'ph', 'fn', 'ln', 'ct', 'st', 'zp', 'country', 'external_id'];
const norm = k => String(k).replace(/([a-z])([A-Z])/g, '$1_$2').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');

// Which placeholder (if any) a value gets, from its key, its parent key and its shape.
function kindOf(key, parent, v) {
  const k = norm(key), p = norm(parent || '');
  if (v == null || typeof v === 'boolean') return null;
  const s = String(v).trim();
  if (!s) return null;
  if (/e_?mail/.test(k)) return 'email';
  if (/(^|_)(phone|mobile|tel|telephone|whatsapp|cell|msisdn)(_|$)|phone_?number/.test(k)) return 'phone';
  if (/(^|_)(birth|dob|birthday|date_of_birth)(_|$)/.test(k)) return 'date_of_birth';
  if (/(^|_)(gender|sex)$/.test(k)) return 'gender';
  if (/(^|_)(ip|ip_address|ipaddress|remote_addr|client_ip|ip_addr)$/.test(k) || IPV6_RX.test(s) || new RegExp('^' + IPV4_RX.source + '$').test(s)) return 'ip';
  if (/user_?agent|^ua$/.test(k) || /^Mozilla\/\d/.test(s)) return 'user_agent';
  if (/fbclid/.test(k)) return 'fbclid';
  if (/(^|_)fbc$/.test(k)) return 'fbc';
  if (/(^|_)fbp$/.test(k)) return 'fbp';
  if (/gclid|ttclid|msclkid|wbraid|gbraid/.test(k)) return 'click_id';
  if (/(^|_)(first|last|full|given|family|middle|sur|contact|customer|display|f|l|lead|person|client)?_?name$|^firstname$|^lastname$|^fullname$|^surname$/.test(k)) {
    if (k === 'name' && NON_PERSON_PARENT.test(p)) return null;
    if (/^(campaign|form|product|item|offer|company|business|calendar|event|page|pipeline|stage|deal|plan|service|ad|adset|location|list|tag|workflow|file|user_agent)_?name$/.test(k)) return null;
    if (/^dealname$|^campaignname$/.test(k)) return null;
    return 'name';
  }
  if (/address|street|addr|(^|_)line_?[12]$/.test(k)) return 'street';
  if (/(^|_)(city|town|locality)$/.test(k)) return 'city';
  if (/(^|_)(state|province|region|county)$/.test(k)) return 'state';
  if (/zip|postal|post_?code|postcode/.test(k)) return 'zip';
  if (/country/.test(k)) return /^[A-Za-z]{2,3}$/.test(s) ? null : 'country';
  if (/(^|_)(note|notes|message|comment|comments|body|description|answer|answers|question|text|bio|remarks)$/.test(k) && typeof v === 'string') return 'text';
  return null;
}

// Replace emails / IPs inside a free string, and query values inside URLs.
function scrubString(s, counts) {
  let out = s;
  if (/^https?:\/\//i.test(out)) {
    const q = out.indexOf('?'), h = out.indexOf('#');
    if (q >= 0) {
      const base = out.slice(0, q), rest = out.slice(q + 1, h > q ? h : undefined);
      const params = rest.split('&').map(kv => { const [name] = kv.split('='); return name ? `${name}=<value>` : kv; });
      counts.url_query = (counts.url_query || 0) + 1;
      out = base + '?' + params.join('&');
    } else if (h >= 0) out = out.slice(0, h);
  }
  out = out.replace(EMAIL_RX, () => { counts.email = (counts.email || 0) + 1; return '<email>'; });
  out = out.replace(IPV4_RX, () => { counts.ip = (counts.ip || 0) + 1; return '<ip>'; });
  if (out.length > 200 && !/^https?:\/\//i.test(out)) { counts.text = (counts.text || 0) + 1; return '<text>'; }
  return out;
}

function redact(payload) {
  const counts = {}, items = [];
  const walk = (v, key, parent, path) => {
    if (Array.isArray(v)) return v.map((x, i) => walk(x, key, parent, `${path}[${i}]`));
    if (v && typeof v === 'object') {
      const o = {}; let n = 0;
      for (const [k, x] of Object.entries(v)) {
        let kk = k;
        if (EMAIL_RX.test(k)) { kk = `<email_key_${++n}>`; counts.email = (counts.email || 0) + 1; }
        EMAIL_RX.lastIndex = 0;
        o[kk] = walk(x, kk, key, path ? `${path}${pathKey(kk)}` : pathKey(kk).replace(/^\./, ''));
      }
      return o;
    }
    const kind = key == null ? null : kindOf(key, parent, v);
    if (kind && !(v && typeof v === 'object')) { counts[kind] = (counts[kind] || 0) + 1; items.push({ path, kind }); return `<${kind}>`; }
    if (typeof v === 'string') return scrubString(v, counts);
    return v;
  };
  const redacted = walk(payload, null, null, '');
  return { redacted, counts, items };
}

const pathKey = k => /^[A-Za-z_$][\w$-]*$/.test(k) ? '.' + k : `["${String(k).replace(/"/g, '\\"')}"]`;
function leafPaths(v, base = '', out = [], arrayCap = 3) {
  if (Array.isArray(v)) { v.slice(0, arrayCap).forEach((x, i) => leafPaths(x, `${base}[${i}]`, out, arrayCap)); if (!v.length) out.push(base); }
  else if (v && typeof v === 'object') { const e = Object.entries(v); if (!e.length) out.push(base); e.forEach(([k, x]) => leafPaths(x, base ? base + pathKey(k) : pathKey(k).replace(/^\./, ''), out, arrayCap)); }
  else out.push(base);
  return out;
}
function parsePath(p) {
  const s = String(p || '').trim().replace(/^\$\.?/, '');
  const toks = []; const rx = /\[(\d+|\*)\]|\["((?:[^"\\]|\\.)*)"\]|\.?([^.[\]]+)/g; let m;
  while ((m = rx.exec(s))) toks.push(m[1] != null ? (m[1] === '*' ? '*' : Number(m[1])) : m[2] != null ? m[2].replace(/\\"/g, '"') : m[3]);
  return toks;
}
function getPath(obj, p) {
  let cur = [obj], wild = false;
  for (const t of parsePath(p)) {
    const next = [];
    for (const c of cur) {
      if (c == null) continue;
      if (t === '*') { if (Array.isArray(c)) { next.push(...c); wild = true; } }
      else if (typeof t === 'number') { if (Array.isArray(c)) next.push(c[t]); }
      else if (typeof c === 'object' && t in c) next.push(c[t]);
    }
    cur = next;
  }
  return wild ? cur.filter(x => x !== undefined) : cur[0];
}

/* ---------------- offline map: key-name rules ---------------- */
const RULES = [
  ['em', /e_?mail/], ['ph', /(^|_)(phone|mobile|tel|telephone|cell)(_|$)|phone_?number/], ['fn', /(^|_)(first_?name|firstname|given_?name|fname)$/], ['ln', /(^|_)(last_?name|lastname|family_?name|surname|lname)$/],
  ['ct', /(^|_)(city|town)$/], ['st', /(^|_)(state|province|region)$/], ['zp', /zip|postal|post_?code/], ['country', /country/],
  ['client_ip_address', /(^|_)(ip|ip_address|ipaddress|client_ip|remote_addr)$/], ['client_user_agent', /user_?agent|^ua$/], ['fbp', /(^|_)fbp$/], ['fbc', /(^|_)fbc$/],
  ['lead_id', /(^|_)(leadgen_id|lead_id|meta_lead_id|fb_lead_id)$/], ['event_id', /pixel_event_id|(^|_)(meta|fb|pixel|dedup)_event_id$/],
  ['event_source_url', /landing_?page|page_?url|source_?url|(^|_)url$|referrer/], ['currency', /currency/], ['content_ids', /(^|_)(sku|product_id|content_id|item_id)s?$/], ['order_id', /(^|_)(order_id|order_number|invoice_id|transaction_id)$/],
  ['content_name', /(^|_)(form|form_name|deal_?name|dealname|product_name|item_name|calendar|offer|service)$/],
];
function heuristicMap(original, paths) {
  const leaf = p => { const t = parsePath(p).filter(x => typeof x === 'string'); return norm(t[t.length - 1] || ''); };
  const parent = p => { const t = parsePath(p).filter(x => typeof x === 'string'); return norm(t[t.length - 2] || ''); };
  const used = new Set(), map = [];
  const take = (f, p, transform = 'none') => { if (p != null && !map.some(m => m.capi_field === f)) { map.push({ capi_field: f, source_path: p, transform }); used.add(p + '|' + f); } };
  for (const [f, rx] of RULES) { const p = paths.find(q => rx.test(leaf(q))); take(f, p); }
  // full name in one field
  if (!map.some(m => m.capi_field === 'fn')) { const p = paths.find(q => /^(full_?name|name|contact_?name|customer_?name)$/.test(leaf(q)) && !NON_PERSON_PARENT.test(parent(q))); if (p) { take('fn', p, 'full_name_first'); take('ln', p, 'full_name_last'); } }
  if (!map.some(m => m.capi_field === 'fbc')) { const p = paths.find(q => /fbclid/.test(leaf(q))); if (p) take('fbc', p, 'fbclid_to_fbc'); }
  if (!map.some(m => m.capi_field === 'external_id')) { const p = paths.find(q => /^(id|contact_id|user_id|customer_id|person_id|lead_id|vid)$/.test(leaf(q)) && /contact|person|customer|user|lead|associated/.test(parent(q) + leaf(q))); take('external_id', p); }
  // time: prefer occurred/created/timestamp keys
  const tp = paths.find(q => /^(timestamp|occurred_at|created_at|event_time|time|submitted_at|date_created|created|updated_at|close_?date)$/.test(leaf(q)));
  if (tp) { const v = getPath(original, tp); take('event_time', tp, typeof v === 'number' ? (v > 1e12 ? 'ms_to_s' : 'none') : /^\d+$/.test(String(v)) ? (Number(v) > 1e12 ? 'ms_to_s' : 'none') : 'iso_to_unix'); }
  const vp = paths.find(q => /^(value|amount|revenue|price|deal_?value|total|order_total|opportunity_value|monetary_value)$/.test(leaf(q)));
  if (vp) { const v = getPath(original, vp); take('value', vp, typeof v === 'string' ? 'string_to_number' : 'none'); }
  // event name from type / stage / status values and object names
  const text = paths.filter(q => /type|event|status|stage|trigger|subscription|topic|action/.test(leaf(q))).map(q => String(getPath(original, q))).join(' ') + ' ' + paths.join(' ');
  const event_name = /won|purchase|paid|payment|order|invoice|closedwon/i.test(text) ? 'Purchase' : /appointment|booked|booking|schedule|meeting|calendar/i.test(text) ? 'Schedule' : /registration|signup|sign_up|register/i.test(text) ? 'CompleteRegistration' : 'Lead';
  const action_source = map.some(m => m.capi_field === 'event_source_url' || m.capi_field === 'client_user_agent') && event_name !== 'Purchase' ? 'website' : 'system_generated';
  const missing = [];
  if (!map.some(m => m.capi_field === 'event_id')) missing.push('event_id');
  if (event_name === 'Purchase') { if (!map.some(m => m.capi_field === 'value')) missing.push('value'); if (!map.some(m => m.capi_field === 'currency')) missing.push('currency'); }
  for (const f of ['em', 'ph', 'fbc', 'client_user_agent', 'external_id']) if (!map.some(m => m.capi_field === f)) missing.push(f);
  return { event_name, custom_event_name: null, action_source, field_map: map, missing_recommended: missing, issues: [], explanation: 'Mapped offline by key-name rules; the event name comes from type / stage words in the payload.' };
}

/* ---------------- build the real event from the original values ---------------- */
const parseMoney = v => { if (typeof v === 'number') return v; const s = String(v ?? '').replace(/[^\d.,-]/g, ''); if (!s) return NaN; const t = s.includes(',') && s.lastIndexOf(',') > s.lastIndexOf('.') ? s.replace(/\./g, '').replace(',', '.') : s.replace(/,/g, ''); return Number(t); };
function toUnix(v, transform) {
  if (v == null || v === '') return { t: null };
  if (typeof v === 'number' || /^\d+(\.\d+)?$/.test(String(v).trim())) {
    const n = Number(v);
    if (n > 1e12 || transform === 'ms_to_s') return { t: Math.floor(n / 1000), note: 'milliseconds converted to seconds' };
    return { t: Math.floor(n) };
  }
  const ms = Date.parse(String(v));
  return Number.isNaN(ms) ? { t: null, note: `"${String(v).slice(0, 40)}" is not a date` } : { t: Math.floor(ms / 1000), note: 'ISO date converted to unix seconds' };
}

function buildEvent(original, mapping, { nowUnix = Math.floor(Date.now() / 1000), pixelId = '<PIXEL_ID>', apiVersion = 'v22.0', testEventCode = 'TEST12345' } = {}) {
  const { CAPI } = root; const steps = [], problems = [];
  const fm = (mapping.field_map || []).filter(m => m && m.capi_field);
  const val = m => m.source_path == null ? undefined : getPath(original, String(m.source_path).replace(/\[0\]/g, m.capi_field === 'content_ids' ? '[*]' : '[0]'));
  const ud = {}, cd = {}; let event_time = null, event_id = null, url = null, timeStep = null;
  // time first: fbc needs it
  const tm = fm.find(m => m.capi_field === 'event_time');
  if (tm) { const raw = val(tm); const r = toUnix(raw, tm.transform); event_time = r.t; timeStep = { f: 'event_time', path: tm.source_path, raw, out: r.t, note: r.note || '' }; if (r.t == null) problems.push(r.note || 'event_time path not found'); }
  if (event_time == null) { event_time = nowUnix; problems.push('no usable event time in the payload: the current time was used'); }
  if (timeStep) steps.push(timeStep);
  const seen = new Set();
  for (const m of fm) {
    if (m.capi_field === 'event_time' || seen.has(m.capi_field + '|' + m.source_path)) continue;
    seen.add(m.capi_field + '|' + m.source_path);
    const f = m.capi_field, raw = val(m);
    const step = { f, path: m.source_path, raw, out: null, note: '' };
    steps.push(step);
    if (m.source_path == null) { step.note = 'not in the payload'; continue; }
    if (raw === undefined) { step.note = 'path not found in the payload'; problems.push(`${f}: path ${m.source_path} not found`); continue; }
    if (raw === null || raw === '') { step.note = 'empty'; continue; }
    if (HASHED.includes(f)) {
      let s = String(raw);
      if (m.transform === 'full_name_first' || m.transform === 'full_name_last') { const parts = s.trim().split(/\s+/); s = m.transform === 'full_name_first' ? parts[0] : (parts.length > 1 ? parts[parts.length - 1] : ''); step.note = 'split from the full name'; }
      if (/^[0-9a-f]{64}$/.test(s)) { ud[f] = [s]; step.out = s; step.note = 'already a SHA-256 hash, sent as is'; continue; }
      const n = CAPI.N[f] ? CAPI.N[f](s) : null;
      if (!n) { step.note = 'could not be normalized: left out'; problems.push(`${f}: "${f === 'em' || f === 'ph' ? 'value' : s}" could not be normalized`); continue; }
      if (f === 'ph' && !/^\s*(\+|00)/.test(String(raw)) && n.length === 11 && n.startsWith('1')) step.note = 'no country code: US +1 assumed';
      step.normalized = n; step.out = CAPI.sha256(n); ud[f] = [step.out];
    } else if (f === 'fbc') {
      const s = String(raw).trim();
      if (/^fb\.\d\.\d+\./.test(s)) { ud.fbc = s; step.out = s; }
      else { ud.fbc = `fb.1.${event_time * 1000}.${s}`; step.out = ud.fbc; step.note = 'built from fbclid (click time unknown: event time used)'; }
    } else if (['client_ip_address', 'client_user_agent', 'fbp'].includes(f)) { ud[f] = String(raw).trim(); step.out = ud[f]; }
    else if (f === 'lead_id') { ud.lead_id = /^\d+$/.test(String(raw)) ? Number(raw) : String(raw); step.out = ud.lead_id; }
    else if (f === 'event_id') { event_id = String(raw).trim(); step.out = event_id; }
    else if (f === 'event_source_url') {
      url = String(raw).trim();
      const q = url.indexOf('?');
      if (q >= 0) { // never send personal data inside the page URL
        const kept = url.slice(q + 1).split('&').filter(kv => { let v = (kv.split('=')[1] || '').replace(/\+/g, ' '); try { v = decodeURIComponent(v); } catch { /* keep raw */ } return !(new RegExp(EMAIL_RX.source).test(v) || /phone|email|name/i.test(kv.split('=')[0])); });
        const clean = url.slice(0, q) + (kept.length ? '?' + kept.join('&') : '');
        if (clean !== url) { step.note = 'personal data removed from the URL query'; url = clean; }
      }
      step.out = url;
    }
    else if (f === 'value') { const n = parseMoney(raw); if (Number.isFinite(n)) { cd.value = Math.round(n * 100) / 100; step.out = cd.value; if (typeof raw === 'string') step.note = 'text converted to a number'; } else { step.note = 'not a number: left out'; problems.push(`value "${String(raw).slice(0, 30)}" is not a number`); } }
    else if (f === 'currency') { cd.currency = String(raw).trim().toUpperCase(); step.out = cd.currency; if (cd.currency !== String(raw).trim()) step.note = 'uppercased'; }
    else if (f === 'content_ids') { cd.content_ids = (Array.isArray(raw) ? raw : [raw]).filter(x => x != null).map(String); step.out = cd.content_ids; }
    else if (f === 'content_name' || f === 'order_id') { cd[f] = String(raw); step.out = cd[f]; }
  }
  const name = mapping.event_name === 'custom' ? (mapping.custom_event_name || 'CustomEvent').replace(/[^\w ]/g, '').slice(0, 40) : mapping.event_name;
  const ev = { event_name: name, event_time, ...(event_id ? { event_id } : {}), action_source: mapping.action_source || 'system_generated', user_data: ud };
  if (url) ev.event_source_url = url;
  if (Object.keys(cd).length) ev.custom_data = cd;
  const validation = CAPI.validate(ev, nowUnix, { standardEvents: [...META_STD, name] });
  const body = { data: [ev], test_event_code: testEventCode, access_token: '<META_ACCESS_TOKEN>' };
  return { event: ev, body, url: `https://graph.facebook.com/${apiVersion}/${pixelId}/events`, steps, problems, validation };
}

// Clean Claude's mapping: only known paths, known fields.
function cleanMapping(out, paths) {
  const known = new Set(paths), warnings = [];
  const ok = p => { if (p == null) return true; const s = String(p).replace(/^\$\.?/, ''); return known.has(s) || paths.some(q => q.replace(/\[\d+\]/g, '[0]') === s.replace(/\[\*\]/g, '[0]')); };
  const field_map = (out.field_map || []).filter(m => {
    if (!ok(m.source_path)) { warnings.push(`${m.capi_field}: "${m.source_path}" is not a path in this payload, ignored.`); return false; }
    return true;
  }).map(m => ({ ...m, source_path: m.source_path == null ? null : String(m.source_path).replace(/^\$\.?/, '') }));
  return { mapping: { ...out, field_map }, warnings };
}

root.CAPILIVE = { kindOf, redact, leafPaths, getPath, parsePath, heuristicMap, buildEvent, cleanMapping, META_STD };
})(typeof window !== 'undefined' ? window : globalThis);
