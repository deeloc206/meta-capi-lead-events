"""Writes n8n/capi-feedback.json: Webhook -> verify -> Code (normalize + hash) -> HTTP to Graph API -> IF error -> Slack.
Template checked for structure by tests; not run against a live n8n, CRM or Meta account."""
import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def node(name, type_, version, pos, params, creds=None, **extra):
    n = {"parameters": params, "id": str(uuid.uuid5(uuid.NAMESPACE_URL, "meta-capi-lead-events/" + name)), "name": name,
         "type": type_, "typeVersion": version, "position": pos}
    if creds:
        n["credentials"] = creds
    n.update(extra)
    return n


VERIFY = r"""
// HMAC check over "<timestamp>.<raw body>" and idempotency by CRM event id (needs NODE_FUNCTION_ALLOW_BUILTIN=crypto).
const crypto = require('crypto');
const seen = $getWorkflowStaticData('global'); seen.ids = seen.ids || {};
const out = [];
for (const item of $input.all()) {
  const h = item.json.headers || {}, ct = (h['content-type'] || '').toLowerCase();
  const raw = item.binary?.data ? Buffer.from(item.binary.data.data, 'base64').toString('utf8') : JSON.stringify(item.json.body);
  const ts = h['x-brightpath-timestamp'] || '', sig = h['x-brightpath-signature'] || '';
  const want = 'sha256=' + crypto.createHmac('sha256', $env.WEBHOOK_SECRET).update(ts + '.' + raw).digest('hex');
  let verdict = 'ok', status = 200;
  if (!ct.startsWith('application/json')) { verdict = 'unsupported_media_type'; status = 415; }
  else if (!ts || Math.abs(Date.now() / 1000 - Number(ts)) > 300) { verdict = 'stale_timestamp'; status = 401; }
  else if (sig.length !== want.length || !crypto.timingSafeEqual(Buffer.from(sig), Buffer.from(want))) { verdict = 'bad_signature'; status = 401; }
  let crm = null;
  if (verdict === 'ok') { try { crm = JSON.parse(raw); } catch (e) { verdict = 'invalid_json'; status = 400; } }
  if (crm && (!crm.event_id || !crm.type || !crm.contact?.id)) { verdict = 'missing_fields'; status = 422; }
  if (crm && verdict === 'ok' && seen.ids[crm.event_id]) { verdict = 'duplicate'; status = 200; }
  if (crm && verdict === 'ok') seen.ids[crm.event_id] = Date.now();
  out.push({ json: { verdict, status, crm } });
}
return out;
"""

from capi.hashing import US_STATES  # noqa: E402

HASH = r"""
// CRM event -> Meta CAPI event. Same rules as capi/hashing.py and capi/events.py.
const crypto = require('crypto');
const sha = v => crypto.createHash('sha256').update(v, 'utf8').digest('hex');
const letters = v => (v || '').trim().toLowerCase().normalize('NFC').replace(/[^\p{L}]/gu, '');
const phone = (v, cc = '1') => { if (!v) return null; let d = v.replace(/\D/g, ''); if (!v.trim().startsWith('+') && cc === '1' && d.length === 10) d = '1' + d; return d.length >= 8 && d.length <= 15 ? d : null; };
const STATES = __STATES__;
const MAP = { 'lead.created': 'Lead', 'appointment.booked': 'Schedule', 'deal.won': 'Purchase' };
const out = [];
for (const item of $input.all()) {
  const crm = item.json.crm, c = crm.contact, a = crm.attribution || {}, name = MAP[crm.type];
  if (!name || (name === 'Schedule' && crm.appointment?.status === 'cancelled')) { out.push({ json: { skip: true, reason: 'not mapped or cancelled', crm } }); continue; }
  const norm = { em: (c.email || '').trim().toLowerCase() || null, ph: phone(c.phone), fn: letters(c.first_name) || null, ln: letters(c.last_name) || null,
    ct: letters(c.city) || null, st: (s => s.length === 2 ? s : STATES[s] || null)((c.state || '').trim().toLowerCase()) || null, zp: ((c.postal_code || '').match(/^\d{5}/) || [null])[0],
    country: (c.country || '').trim().toLowerCase() || null, external_id: c.id };
  const user_data = {};
  for (const [k, v] of Object.entries(norm)) if (v) user_data[k] = [sha(v)];
  if (a.ip) user_data.client_ip_address = a.ip;
  if (a.user_agent) user_data.client_user_agent = a.user_agent;
  if (a.fbp) user_data.fbp = a.fbp;
  if (a.fbc) user_data.fbc = a.fbc; else if (a.fbclid && a.landing_at) user_data.fbc = `fb.1.${Date.parse(a.landing_at)}.${a.fbclid}`;
  const src = name === 'Purchase' ? 'system_generated' : name === 'Schedule' && crm.appointment?.source !== 'booking_widget' ? 'phone_call' : 'website';
  const event = { event_name: name, event_time: Math.floor(Date.parse(crm.timestamp) / 1000), action_source: src, user_data, custom_data: {},
    event_id: name === 'Purchase' ? `purchase_${crm.opportunity?.id}` : (name === 'Lead' ? a.pixel_event_id : crm.appointment?.pixel_event_id) || `${name.toLowerCase()}_${c.id}` };
  if (src === 'website') event.event_source_url = a.landing_page || crm.appointment?.page_url;
  if (name === 'Purchase') { if (crm.opportunity?.value != null) event.custom_data.value = Number(crm.opportunity.value); if (crm.opportunity?.currency) event.custom_data.currency = String(crm.opportunity.currency).toUpperCase(); }
  const errors = [];
  if (name === 'Purchase' && (event.custom_data.value == null || !event.custom_data.currency)) errors.push('Purchase requires value and currency');
  if (Date.now() / 1000 - event.event_time > 7 * 86400) errors.push('event older than 7 days');
  if (src === 'website' && (!event.event_source_url || !user_data.client_user_agent)) errors.push('website event needs event_source_url and client_user_agent');
  out.push({ json: { crm_event_id: crm.event_id, ok: errors.length === 0, errors: errors.join('; '),
    graphBody: { data: [event], ...($env.META_TEST_EVENT_CODE ? { test_event_code: $env.META_TEST_EVENT_CODE } : {}) } } });
}
return out;
"""

SHEETS = {"googleSheetsOAuth2Api": {"id": "", "name": "Google Sheets"}}
SLACK = {"slackApi": {"id": "", "name": "Slack"}}
DLQ_SHEET = {"__rl": True, "mode": "id", "value": "={{ $env.DLQ_SHEET_ID }}"}


def if_node(name, pos, left, op, right=""):
    cond = {"leftValue": left, "rightValue": right, "operator": op}
    return node(name, "n8n-nodes-base.if", 2.2, pos, {"conditions": {"options": {"caseSensitive": True, "typeValidation": "loose", "version": 2},
                                                                       "conditions": [cond], "combinator": "and"}, "options": {}})


nodes = [
    node("CRM webhook", "n8n-nodes-base.webhook", 2, [0, 200], {"httpMethod": "POST", "path": "crm-events", "responseMode": "responseNode",
                                                                 "options": {"rawBody": True}}, webhookId=str(uuid.uuid5(uuid.NAMESPACE_URL, "capi-hook"))),
    node("Verify signature + dedupe", "n8n-nodes-base.code", 2, [220, 200], {"jsCode": VERIFY.strip()}),
    if_node("Accepted?", [440, 200], "={{ $json.verdict }}", {"type": "string", "operation": "equals"}, "ok"),
    node("Reply: rejected or duplicate", "n8n-nodes-base.respondToWebhook", 1.1, [660, 340],
         {"respondWith": "json", "responseBody": "={{ JSON.stringify({ status: $json.verdict }) }}",
          "options": {"responseCode": "={{ $json.status }}"}}),
    node("Reply: 200 received", "n8n-nodes-base.respondToWebhook", 1.1, [660, 60], {"respondWith": "json", "responseBody": "={\"status\":\"received\"}", "options": {}}),
    node("Normalize + hash (CAPI event)", "n8n-nodes-base.code", 2, [880, 60], {"jsCode": HASH.strip().replace("__STATES__", json.dumps(US_STATES))}),
    if_node("Valid event?", [1100, 60], "={{ $json.ok }}", {"type": "boolean", "operation": "true", "singleValue": True}),
    node("Meta CAPI: POST /events", "n8n-nodes-base.httpRequest", 4.2, [1320, -20], {
        "method": "POST", "url": "=https://graph.facebook.com/{{ $env.GRAPH_API_VERSION || 'v22.0' }}/{{ $env.META_PIXEL_ID }}/events",
        "sendBody": True, "specifyBody": "json",
        "jsonBody": "={{ JSON.stringify({ ...$json.graphBody, access_token: $env.META_ACCESS_TOKEN }) }}",
        "options": {"timeout": 20000, "response": {"response": {"fullResponse": True, "neverError": True}}}},
        retryOnFail=True, maxTries=3, waitBetweenTries=2000),
    if_node("Graph error?", [1540, -20], "={{ $json.statusCode }}", {"type": "number", "operation": "gte"}, 400),
    node("Dead letter: append row", "n8n-nodes-base.googleSheets", 4.5, [1760, 120], {
        "operation": "append", "documentId": DLQ_SHEET, "sheetName": {"__rl": True, "mode": "name", "value": "dead_letter"},
        "columns": {"mappingMode": "defineBelow", "value": {
            "crm_event_id": "={{ $('Normalize + hash (CAPI event)').item.json.crm_event_id }}",
            "stage": "={{ $json.statusCode ? 'graph' : 'validate' }}",
            "error": "={{ $json.body?.error?.message || $('Normalize + hash (CAPI event)').item.json.errors }}",
            "payload": "={{ JSON.stringify($('Normalize + hash (CAPI event)').item.json.graphBody) }}",
            "created_at": "={{ $now.toISO() }}"}}, "options": {}}, SHEETS),
    node("Slack: CAPI alert", "n8n-nodes-base.slack", 2.3, [1980, 120], {
        "select": "channel", "channelId": {"__rl": True, "mode": "id", "value": "={{ $env.SLACK_ALERTS_CHANNEL }}"},
        "text": "=:rotating_light: CAPI event {{ $('Normalize + hash (CAPI event)').item.json.crm_event_id }} not sent: {{ $json.error }}. Parked in the dead-letter sheet for replay.",
        "otherOptions": {}}, SLACK),
]
edges = [("CRM webhook", 0, "Verify signature + dedupe"), ("Verify signature + dedupe", 0, "Accepted?"),
         ("Accepted?", 0, "Reply: 200 received"), ("Accepted?", 1, "Reply: rejected or duplicate"),
         ("Reply: 200 received", 0, "Normalize + hash (CAPI event)"), ("Normalize + hash (CAPI event)", 0, "Valid event?"),
         ("Valid event?", 0, "Meta CAPI: POST /events"), ("Valid event?", 1, "Dead letter: append row"),
         ("Meta CAPI: POST /events", 0, "Graph error?"), ("Graph error?", 0, "Dead letter: append row"),
         ("Dead letter: append row", 0, "Slack: CAPI alert")]
conn = {}
for a, o, b in edges:
    outs = conn.setdefault(a, {"main": []})["main"]
    while len(outs) <= o:
        outs.append([])
    outs[o].append({"node": b, "type": "main", "index": 0})
wf = {"name": "CRM events to Meta Conversions API", "nodes": nodes, "connections": conn, "pinData": {},
      "settings": {"executionOrder": "v1"}, "active": False}
(ROOT / "n8n").mkdir(exist_ok=True)
(ROOT / "n8n" / "capi-feedback.json").write_text(json.dumps(wf, indent=2))
print("wrote n8n/capi-feedback.json with", len(nodes), "nodes")
