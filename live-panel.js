// "Try it with your own data" panel: paste a CRM / webhook payload. The browser redacts personal values
// (live-capi.js), Claude maps the redacted payload to CAPI fields via the shared demo-ai-gateway (task
// capi-map-payload), then code builds the real event from the original values (normalize + SHA-256),
// validates and scores it, and shows the Graph API request (dry run: nothing is sent to Meta).
(() => {
const L = window.CAPILIVE, R = window.RUN, $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const OFFLINE = "Live AI isn't connected on this copy. Showing the offline engine instead.";
const MAX = 8000;
const FIELD = { em: 'Email', ph: 'Phone', fn: 'First name', ln: 'Last name', ct: 'City', st: 'State', zp: 'Zip', country: 'Country', external_id: 'External ID', client_ip_address: 'IP address', client_user_agent: 'User agent',
  fbc: 'Click ID (fbc)', fbp: 'Browser ID (fbp)', lead_id: 'Meta lead ID', event_id: 'event_id (dedup)', event_time: 'event_time', event_source_url: 'Page URL', value: 'Value', currency: 'Currency', content_ids: 'content_ids', content_name: 'content_name', order_id: 'order_id' };
const HASHED = new Set(['em', 'ph', 'fn', 'ln', 'ct', 'st', 'zp', 'country', 'external_id']);
const S = { last: null };

// Examples: fictional people, 555-01xx phones, documentation-range IPs, example.* domains. Times are set to "now".
function examples() {
  const now = Date.now();
  const lead = JSON.parse(JSON.stringify((R.inspector.find(i => i.id === 'evt_1001_lead') || R.inspector[0]).raw));
  lead.timestamp = new Date(now - 3 * 60e3).toISOString().replace(/\.\d+Z$/, 'Z');
  if (lead.attribution) { lead.attribution.landing_at = new Date(now - 5 * 60e3).toISOString().replace(/\.\d+Z$/, 'Z'); lead.attribution.pixel_event_id = 'lead.c_1001.' + Math.floor((now - 3 * 60e3) / 1000); }
  return [
    { id: 'hubspot', label: 'HubSpot-style "deal won" (time in ms, amount as text, no event_id)', payload: {
      subscriptionType: 'deal.propertyChange', eventId: 48213377, occurredAt: now - 2 * 3600e3, objectType: 'deal',
      properties: { dealname: 'Invisalign package', dealstage: 'closedwon', amount: '4,250.00', deal_currency_code: 'usd' },
      associatedContact: { id: 90210, firstname: 'Maria', lastname: 'Okafor-Lindqvist', email: ' Maria.Okafor@Example.org ', phone: '(415) 555-0142', notes: 'Prefers evening calls',
        address: { street: '12 Example Ave', city: 'San Francisco', state: 'California', zip: '94103-2211', country: 'United States' } },
      tracking: { fbclid: 'IwAR3demoMariaOk', _fbp: 'fb.1.' + (now - 86400e3) + '.9988776655', ip: '198.51.100.23', userAgent: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 14_6) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15', landingPage: 'https://coastline-smile.example/invisalign?utm_source=facebook&fbclid=IwAR3demoMariaOk' } } },
    { id: 'typeform', label: 'Form tool "lead" with one full-name field', payload: {
      event_type: 'form_response', form_response: { form_id: 'lead-whitening', submitted_at: new Date(now - 10 * 60e3).toISOString(),
        hidden: { fbclid: 'IwAR9demoTomK', fbp: 'fb.1.' + (now - 3600e3) + '.5544332211', page_url: 'https://coastline-smile.example/offer/whitening', pixel_event_id: 'lead.tf.' + Math.floor(now / 1000) },
        answers: [{ field: 'full_name', text: 'Tomás Kowalczyk' }, { field: 'email', email: 'tom.k@example.net' }, { field: 'phone_number', phone_number: '+1 619 555 0177' }] } } },
    { id: 'ghl', label: 'GoHighLevel-style lead from this demo (evt_1001)', payload: lead },
  ];
}

const fmtCount = c => Object.entries(c).map(([k, n]) => `${n} ${k.replace(/_/g, ' ')}${n > 1 && !/query|text/.test(k) ? 's' : ''}`).join(', ');
const cost = r => r && r.model ? `<small class="mute">Claude · ${esc(r.model)} · $${Number(r.cost_usd || 0).toFixed(4)}${r.usage ? ' · ' + (r.usage.input_tokens + r.usage.output_tokens) + ' tokens' : ''}</small>` : '';
const notice = msg => { $('#lv-notice').innerHTML = msg ? `<p class="lv-notice">${esc(msg)}</p>` : ''; };

function prepare() {
  const text = $('#lv-in').value;
  $('#lv-count').textContent = `${text.length.toLocaleString('en-US')} / ${MAX.toLocaleString('en-US')} characters`;
  if (!text.trim()) { $('#lv-sent').textContent = 'Paste a payload to see what would be sent.'; $('#lv-red-sum').textContent = ''; return null; }
  let original;
  try { original = JSON.parse(text); } catch (e) { $('#lv-sent').textContent = '—'; $('#lv-red-sum').innerHTML = `<span class="tag bad">not valid JSON</span> ${esc(e.message)}`; return null; }
  if (!original || typeof original !== 'object') { $('#lv-red-sum').innerHTML = '<span class="tag bad">needs a JSON object or array</span>'; return null; }
  const red = L.redact(original);
  const redText = JSON.stringify(red.redacted, null, 1), paths = L.leafPaths(red.redacted).slice(0, 200);
  $('#lv-sent').textContent = redText;
  $('#lv-red-sum').innerHTML = Object.keys(red.counts).length ? `<span class="tag ok">replaced in your browser</span> ${esc(fmtCount(red.counts))}. Keys and structure are kept.` : '<span class="tag">nothing personal detected</span> Check the preview before sending.';
  const tooBig = redText.length > MAX;
  return { original, red, redText, paths, tooBig };
}

function renderMap(mapping, by, resp, warnings) {
  const rows = mapping.field_map.map(m => `<tr><td>${esc(FIELD[m.capi_field] || m.capi_field)}</td><td class="h">${esc(m.source_path ?? '—')}</td><td class="small">${m.transform && m.transform !== 'none' ? esc(m.transform.replace(/_/g, ' ')) : ''}</td></tr>`).join('');
  const sev = { high: 'bad', medium: 'warn', low: '' };
  $('#lv-map').innerHTML = `<h3>Mapping ${by === 'claude' ? 'by Claude' : 'by key-name rules (offline)'}</h3>
    <p style="margin:0 0 6px"><span class="tag ok">${esc(mapping.event_name === 'custom' ? 'custom: ' + (mapping.custom_event_name || '') : mapping.event_name)}</span> <span class="tag">${esc(mapping.action_source)}</span> ${cost(resp)}</p>
    <p class="small" style="margin:0 0 8px">${esc(mapping.explanation || '')}</p>
    <div class="scroll"><table><tr><th>CAPI field</th><th>Path in your payload</th><th>Transform</th></tr>${rows}</table></div>
    ${mapping.missing_recommended && mapping.missing_recommended.length ? `<p class="small"><b>Missing, recommended:</b> ${mapping.missing_recommended.map(f => esc(FIELD[f] || f)).join(', ')}</p>` : ''}
    ${mapping.issues && mapping.issues.length ? `<ul class="plain">${mapping.issues.map(i => `<li><span class="tag ${sev[i.severity] || ''}">${esc(i.severity)}</span> ${esc(i.text)}</li>`).join('')}</ul>` : ''}
    ${warnings.length ? `<ul class="plain">${warnings.map(w => `<li><span class="tag warn">ignored</span> ${esc(w)}</li>`).join('')}</ul>` : ''}`;
}

function renderBuilt(b) {
  const v = b.validation, m = v.match;
  const val = (s) => s.raw === undefined ? '<span class="mute">—</span>' : `<code>${esc(JSON.stringify(s.raw).slice(0, 60))}</code>`;
  const out = s => s.out == null ? '<span class="mute">—</span>' : HASHED.has(s.f) ? `<span class="h">${esc(String(s.out).slice(0, 16))}…</span>` : `<span class="h">${esc(JSON.stringify(s.out).slice(0, 60))}</span>`;
  $('#lv-out').innerHTML = `<h3>Built by code from your original values</h3>
    <div class="cols2"><div><div class="scroll"><table><tr><th>Field</th><th>Your value (stays here)</th><th>Normalized</th><th>Sent to Meta</th></tr>${b.steps.map(s => `<tr><td>${esc(FIELD[s.f] || s.f)}${s.note ? `<div class="small mute">${esc(s.note)}</div>` : ''}</td><td>${val(s)}</td><td>${esc(s.normalized ?? '')}</td><td>${out(s)}</td></tr>`).join('')}</table></div>
      ${b.problems.length ? `<ul class="plain">${b.problems.map(p => `<li><span class="tag warn">code</span> ${esc(p)}</li>`).join('')}</ul>` : ''}</div>
    <div id="lv-val"><div class="gauge"><b>${m.score}</b><span>/ 10 · ${esc(m.grade)}</span></div><div class="bar"><i style="width:${m.score * 10}%"></i></div>
      ${v.errors.length ? `<h3>Blocking errors</h3><ul class="plain">${v.errors.map(e => `<li><span class="tag bad">error</span> ${esc(e)}</li>`).join('')}</ul>` : '<p class="small"><span class="tag ok">valid</span> ready to send (dry run)</p>'}
      ${v.warnings.length ? `<ul class="plain">${v.warnings.map(e => `<li><span class="tag warn">warning</span> ${esc(e)}</li>`).join('')}</ul>` : ''}
      ${m.missing.length ? `<p class="small"><b>Would add the most:</b> ${m.missing.slice(0, 3).map(x => `${esc(x.key)} (+${x.adds})`).join(', ')}</p>` : ''}</div></div>
    <h3>Graph API request (dry run, not sent)</h3><pre class="code" id="lv-graph">POST ${esc(b.url)}\nContent-Type: application/json\n\n${esc(JSON.stringify(b.body, null, 2))}</pre>`;
}

async function run() {
  const P = prepare(); if (!P) return;
  notice('');
  if (P.tooBig) { notice(`The payload is ${P.redText.length.toLocaleString('en-US')} characters after redaction; the demo accepts up to ${MAX.toLocaleString('en-US')}. Trim it and try again.`); return; }
  $('#lv-run').disabled = true; $('#lv-map').innerHTML = '<p class="small mute">Mapping…</p>'; $('#lv-out').innerHTML = '';
  let resp = null, mapping = null, by = 'rules', warnings = [];
  if (window.LiveAI && LiveAI.configured()) {
    resp = await LiveAI.call('capi-map-payload', { payload_redacted: P.redText, leaf_paths: P.paths });
    if (resp.ok && resp.output) { const c = L.cleanMapping(resp.output, P.paths); mapping = c.mapping; warnings = c.warnings; by = 'claude'; }
    else notice(`${resp.message || 'The live AI could not answer.'} Showing the offline engine instead.`);
  } else notice(OFFLINE);
  if (!mapping) mapping = L.heuristicMap(P.original, P.paths);
  const pixel = (R.graph_url.match(/\/(\d+)\/events/) || [])[1] || '<PIXEL_ID>', ver = (R.graph_url.match(/\/(v\d+\.\d+)\//) || [])[1] || 'v22.0';
  const built = L.buildEvent(P.original, mapping, { pixelId: pixel, apiVersion: ver, testEventCode: 'TEST12345' });
  S.last = { mapping, by, resp, built, sent: P.redText };
  renderMap(mapping, by, resp && resp.ok ? resp : null, warnings);
  renderBuilt(built);
  $('#lv-json').textContent = JSON.stringify({ mapping, event: built.event }, null, 2);
  $('#lv-run').disabled = false;
}

const EX = examples();
$('#lv-ex').innerHTML = EX.map(e => `<option value="${e.id}">${esc(e.label)}</option>`).join('');
$('#lv-example').addEventListener('click', () => { const e = EX.find(x => x.id === $('#lv-ex').value) || EX[0]; $('#lv-in').value = JSON.stringify(e.payload, null, 2); prepare(); });
$('#lv-in').addEventListener('input', prepare);
$('#lv-run').addEventListener('click', () => { run(); });
$('#lv-mode').textContent = window.LiveAI && LiveAI.configured() ? 'Live AI connected: Claude maps the redacted payload.' : 'Live AI is not connected on this copy: key-name rules map it instead.';
prepare();
window.LIVEPANEL = { run, prepare, state: S };
})();
