// Demo page: renders the real output of `python3 -m capi.demo` (site/data.js -> window.RUN).
(() => {
const R = window.RUN, $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const money = v => '$' + Number(v || 0).toLocaleString('en-US', { maximumFractionDigits: 0 });
const KEYS = { em: 'Email', ph: 'Phone', fn: 'First name', ln: 'Last name', ct: 'City', st: 'State', zp: 'Zip', country: 'Country', external_id: 'External ID' };
const outcomeTag = o => {
  if (!o) return '<span class="tag">not delivered</span>';
  const s = o.status, cls = s === 'sent' ? 'ok' : ['dead_lettered', 'bad_signature', 'unsupported_media_type', 'missing_fields'].includes(s) ? 'bad' : 'warn';
  return `<span class="tag ${cls}">${esc(s.replace(/_/g, ' '))}</span>`;
};

/* ---------- 1. inspector ---------- */
$('#pick').innerHTML = R.inspector.map(i => `<button data-id="${esc(i.id)}"><b>${esc(i.id)}</b><span>${esc(i.type || 'no type')} · ${esc((i.outcome || {}).status || '')}</span></button>`).join('');
const show = id => {
  const i = R.inspector.find(x => x.id === id);
  document.querySelectorAll('#pick button').forEach(b => b.classList.toggle('sel', b.dataset.id === id));
  $('#raw').textContent = JSON.stringify(i.raw, null, 2);
  if (!i.normalized) {
    $('#norm').innerHTML = `<p class="mute small">${esc(i.skipped ? 'Not sent: ' + i.skipped : i.error || 'Not mapped')}</p>`;
    $('#capi').textContent = '—';
    $('#val').innerHTML = `<h3>Outcome</h3><p>${outcomeTag(i.outcome)}</p><p class="small">${esc((i.outcome || {}).note || '')}</p>`;
    return;
  }
  const ud = i.capi.data[0].user_data;
  $('#norm').innerHTML = `<table><tr><th>Key</th><th>CRM value</th><th>Normalized</th><th>SHA-256</th></tr>${Object.entries(KEYS).map(([k, lab]) => {
    const src = { em: 'email', ph: 'phone', fn: 'first_name', ln: 'last_name', ct: 'city', st: 'state', zp: 'postal_code', country: 'country', external_id: 'id' }[k];
    const rawv = i.raw.contact[src];
    return `<tr><td>${lab}</td><td>${rawv == null ? '<span class="mute">—</span>' : '<code>' + esc(JSON.stringify(rawv)) + '</code>'}</td><td>${esc(i.normalized[k] ?? '—')}</td><td class="h">${ud[k] ? esc(ud[k][0].slice(0, 16)) + '…' : '—'}</td></tr>`;
  }).join('')}<tr><td>fbc</td><td colspan="2">${esc(i.raw.attribution?.fbclid ? 'from fbclid ' + i.raw.attribution.fbclid : '—')}</td><td class="h">${esc(ud.fbc || '—')}</td></tr>
  <tr><td>fbp, IP, UA</td><td colspan="3" class="small">${['fbp', 'client_ip_address', 'client_user_agent'].map(k => ud[k] ? `${k} sent as is` : `${k} missing`).join(' · ')}</td></tr></table>`;
  $('#capi').textContent = `POST ${R.graph_url}\n` + JSON.stringify(i.capi, null, 2);
  const v = i.validation, m = v.match;
  $('#val').innerHTML = `<h3>Validation and match score</h3>
   <div class="gauge"><b>${m.score}</b><span>/ 10 · ${esc(m.grade)}</span></div><div class="bar"><i style="width:${m.score * 10}%"></i></div>
   <p class="small" style="margin:0">${esc(m.explanation)}</p>
   ${v.errors.length ? `<h3>Blocking errors</h3><ul class="plain">${v.errors.map(e => `<li><span class="tag bad">error</span> ${esc(e)}</li>`).join('')}</ul>` : '<p class="small"><span class="tag ok">valid</span> ready to send</p>'}
   ${v.warnings.length ? `<ul class="plain">${v.warnings.map(e => `<li><span class="tag warn">warning</span> ${esc(e)}</li>`).join('')}</ul>` : ''}
   ${m.missing.length ? `<h3>Missing match keys</h3><ul class="plain">${m.missing.map(x => `<li><b>${esc(x.key)}</b> +${x.adds}</li>`).join('')}</ul>` : ''}
   <h3>Outcome in the run</h3><p style="margin:0">${outcomeTag(i.outcome)} <span class="small mute">${esc((i.outcome || {}).note || '')}</span></p>`;
};
document.querySelectorAll('#pick button').forEach(b => b.addEventListener('click', () => show(b.dataset.id)));

/* ---------- try your own ---------- */
const tryIt = () => {
  const N = CAPI.N, rows = [['em', 'Email', N.em($('#t-em').value)], ['ph', 'Phone', N.ph($('#t-ph').value)], ['fn', 'First name', N.fn($('#t-fn').value)],
    ['ln', 'Last name', N.ln($('#t-ln').value)], ['ct', 'City', N.ct($('#t-ct').value)], ['st', 'State', N.st($('#t-st').value)], ['zp', 'Zip', N.zp($('#t-zp').value)]];
  const ud = {}; rows.forEach(([k, , v]) => { if (v) ud[k] = [CAPI.sha256(v)]; });
  const s = CAPI.score(ud);
  $('#t-out').innerHTML = `<table><tr><th>Key</th><th>Normalized</th><th>SHA-256 (what Meta receives)</th></tr>${rows.map(([k, lab, v]) => `<tr><td>${lab}</td><td>${v ? esc(v) : '<span class="tag bad">invalid or empty</span>'}</td><td class="h">${v ? esc(ud[k][0]) : '—'}</td></tr>`).join('')}</table>
   <p class="small">Score from these keys alone: <b>${s.score}/10 (${s.grade})</b>. ${s.missing.length ? 'A funnel would add ' + esc(s.missing.slice(0, 3).map(x => x.key).join(', ')) + '.' : ''}</p>`;
};
['#t-em', '#t-ph', '#t-fn', '#t-ln', '#t-ct', '#t-st', '#t-zp'].forEach(s => $(s).addEventListener('input', tryIt));

/* ---------- 2. deliveries + DLQ ---------- */
$('#deliv').innerHTML = `<table><tr><th>Webhook</th><th class="num">HTTP</th><th>Result</th></tr>${R.deliveries.map(d => `<tr><td><b>${esc(d.event)}</b>${d.attempt > 1 ? ` <span class="tag">attempt ${d.attempt}</span>` : ''}${d.note ? `<div class="small mute">${esc(d.note)}</div>` : ''}</td><td class="num">${d.http_status}</td><td>${outcomeTag({ status: d.result })}${d.detail ? `<div class="small mute">${esc(Array.isArray(d.detail) ? 'missing: ' + d.detail.join(', ') : d.detail)}</div>` : ''}</td></tr>`).join('')}</table>`;
let replayed = false;
const drawDlq = () => {
  const list = R.dead_letter_before_replay;
  const res = Object.fromEntries(R.replay.map(r => [r.dead_letter_id, r]));
  $('#dlq').innerHTML = `<h3>Dead-letter queue ${replayed ? 'after replay' : `(${list.length} open)`}</h3><ul class="plain">${list.map(d => {
    const r = res[d.id], done = replayed && r && r.result === 'sent';
    return `<li><b>#${d.id} ${esc(d.crm_event_id)}</b> <span class="tag">${esc(d.stage)}</span> ${replayed ? (done ? '<span class="tag ok">replayed, sent</span>' : '<span class="tag bad">still open</span>') : ''}<div class="small mute">${esc(d.error)}</div></li>`;
  }).join('')}</ul>
  <p class="small mute">${replayed ? `${R.replay.filter(r => r.result === 'sent').length} sent, ${R.dead_letter_after_replay.length} still open. Same as <code>python3 -m capi.replay</code>; nothing is sent twice.` : 'The rate limit window passes and the token is refreshed; then press Replay.'}</p>`;
};
$('#replay').addEventListener('click', () => { replayed = true; drawDlq(); $('#replay').disabled = true; });

/* ---------- 3. doctor ---------- */
const drawDoctor = () => {
  const only = $('#only-bad').checked, sevCls = { high: 'bad', medium: 'warn', low: '', none: 'ok' };
  const rows = R.doctor.filter(d => !only || !['ok', 'ignored'].includes(d.category));
  $('#doctor').innerHTML = `<tr><th>Time (UTC)</th><th>Source</th><th>Event</th><th class="num">HTTP</th><th>Diagnosis</th><th>Fix</th></tr>` + rows.map(d => `<tr><td class="small">${esc(d.at.slice(5, 16).replace('T', ' '))}</td><td>${esc(d.source)}</td><td class="small">${esc(d.event_id || '—')}${d.note ? `<div class="mute">${esc(d.note)}</div>` : ''}</td><td class="num">${d.status ?? '—'}</td><td><span class="tag ${sevCls[d.severity]}">${esc(d.severity)}</span> ${esc(d.title)}</td><td class="small">${esc(d.fix)}</td></tr>`).join('');
};
$('#only-bad').addEventListener('change', drawDoctor);
$('#slack').textContent = R.slack_alert;

/* ---------- 4. attribution ---------- */
const attrTable = (title, rows) => `<h3>${title}</h3><table><tr><th>Channel</th><th class="num">Leads</th><th class="num">Booked</th><th class="num">Won</th><th class="num">Revenue</th></tr>${rows.map(r => `<tr><td>${esc(r.channel)}</td><td class="num">${r.leads}</td><td class="num">${r.booked}</td><td class="num">${r.won}</td><td class="num">${money(r.revenue)}</td></tr>`).join('')}</table>`;
$('#ft').innerHTML = attrTable('First touch', R.attribution.first_touch);
$('#lt').innerHTML = attrTable('Last touch (before the lead form)', R.attribution.last_touch);
$('#contacts').innerHTML = `<table><tr><th>Contact</th><th>First touch</th><th>Last touch</th><th class="num">Touches</th><th>Booked</th><th class="num">Won</th><th>fbc from fbclid</th></tr>${R.attribution.contacts.map(c => `<tr><td>${esc(c.name)} <span class="small mute">${esc(c.contact_id)}</span></td><td>${esc(c.first_touch)} <span class="small mute">${esc(c.first_campaign)}</span></td><td>${esc(c.last_touch)} <span class="small mute">${esc(c.last_campaign)}</span></td><td class="num">${c.touches}</td><td>${c.booked ? 'yes' : '—'}</td><td class="num">${c.won_value ? money(c.won_value) : '—'}</td><td class="h">${esc(c.fbc || '—')}</td></tr>`).join('')}</table>`;

/* ---------- reset ---------- */
const reset = () => { replayed = false; $('#replay').disabled = false; drawDlq(); show(R.inspector[0].id); $('#only-bad').checked = true; drawDoctor(); };
const rb = document.createElement('button'); rb.id = 'reset-all'; rb.type = 'button'; rb.textContent = 'Reset'; rb.hidden = true; document.body.appendChild(rb);
rb.addEventListener('click', reset);
reset(); tryIt();
})();
