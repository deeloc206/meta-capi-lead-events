# Meta CAPI Lead Events

Turns CRM webhooks (lead created, appointment booked, deal won) into hashed Meta Conversions API events with a match score, parks failures in a replayable dead-letter queue, diagnoses broken webhook deliveries in plain English and reports first-touch vs last-touch attribution.

**Live demo:** https://deeloc206.github.io/meta-capi-lead-events/ (after publishing; locally open index.html)

> Demo project with sample data (a fictional agency, "Brightpath Media", and its fictional client "Coastline Smile Studio"; contacts use 555-01xx phones, documentation-range IPs and made-up click IDs and pixel ID). The webhook receiver, signature check, idempotency, hashing, validation, dead-letter queue, replay, doctor and attribution all run for real on the sample data. Meta Graph API calls run in **DRY_RUN** (the default): the exact request bodies are written to `out/outbox.jsonl` and two failures (a 429 and an expired token) are simulated; nothing was sent to Meta, and no live GoHighLevel account was used. Payloads are GoHighLevel-like, not an exact copy of GHL's schema. The n8n workflow is a template checked for structure, not run.

## Live mode: try it with your own payload
The page has a **"Try it with your own data"** panel at the top. A visitor pastes any CRM or webhook JSON body (GoHighLevel, HubSpot, a form tool, Zapier, their own; up to 8,000 characters) or presses **Fill with an example** (a HubSpot-style won deal with the time in milliseconds and the amount as text, a form-tool lead with one full-name field, or this demo's GoHighLevel-style lead).

| Step | Done by | What happens |
|---|---|---|
| Redact | code, in the browser (`live-capi.js`) | Every value that looks like personal data is replaced with a typed placeholder (`"<email>"`, `"<phone>"`, `"<name>"`, `"<street>"`, `"<city>"`, `"<state>"`, `"<zip>"`, `"<ip>"`, `"<user_agent>"`, `"<fbclid>"`, `"<fbp>"`, `"<date_of_birth>"`, `"<text>"` for notes), by key name and by shape (emails and IPs inside any string, URL query values). Keys, structure, ids, amounts, currencies, times and business names (campaign, form, location, deal) stay, so the mapping can be judged. The visitor sees exactly what will be sent. |
| Map | **Claude**, gateway task `capi-map-payload` | Gets the redacted JSON and its list of leaf paths. Returns the Meta standard event (or `custom`), `action_source`, a `field_map` of CAPI fields (`em, ph, fn, ln, ct, st, zp, country, external_id, client_ip_address, client_user_agent, fbc, fbp, lead_id, event_id, event_time, event_source_url, value, currency, content_ids, content_name, order_id`) to payload paths with a transform (`ms_to_s`, `iso_to_unix`, `string_to_number`, `fbclid_to_fbc`, `full_name_first/last`), `missing_recommended`, `issues` with severity, and a short explanation. Code ignores any path that is not in the payload. The gateway refuses a body that still contains an email or IP address. |
| Build | code, in the browser | The CAPI event is built from the **original** local values: the same normalization and SHA-256 as `engine.js` (which matches `capi/hashing.py`), milliseconds to seconds, ISO dates to unix time, text amounts to numbers, currency uppercased, fbc built from a raw fbclid, full names split, personal data stripped from the page URL's query. |
| Validate | code, in the browser | `CAPI.validate` (a port of `capi/validator.py`, same messages; a test compares it with the Python run) and the match score; the Graph API request (`POST https://graph.facebook.com/v22.0/<pixel>/events` with `data`, `test_event_code`, token placeholder) is shown, **dry run only**. |

Without the gateway (`live-config.js` has an empty URL) or when a call fails, the page says so ("Live AI isn't connected on this copy. Showing the offline engine instead.") and maps the payload with key-name rules, then builds and validates the event the same way. Model and cost of each live call are shown in small text.

Claude runs through the shared **demo-ai-gateway** (one Cloudflare Worker for all portfolio demos: fixed system prompt and JSON schema per task, input caps, per-visitor rate limit, daily spend cap). The Claude API key lives only in the gateway as a Worker secret; this repo and the page contain no key. Meta's Graph API stays offline (dry run), as does GoHighLevel.

## The problem
The pixel alone misses leads (ad blockers, iOS), and the events that matter for optimization (booked call, closed deal) happen in the CRM, not in the browser. When the server-side feedback loop is built, it breaks quietly: a webhook switches to form data, a token expires, the CRM retries and creates duplicates, a Purchase goes out without currency, phones are hashed without the country code and the match quality drops. Agencies find out days later from the numbers.

## What it does
- **Webhook receiver** (`http.server`): `POST /webhooks/crm`, HMAC-SHA256 signature over `timestamp.body` with a shared secret and a 5 minute window, `Content-Type` check, required-field check, `GET /health`.
- **Idempotent processing:** every CRM `event_id` is stored in SQLite; retries return `duplicate`. A second check on the Meta `event_id` + `event_name` means two CRM events that describe the same conversion are sent once.
- **CAPI event builder:** `lead.created → Lead`, `appointment.booked → Schedule` (cancelled ones skipped), `deal.won → Purchase` with `value` + `currency`. `event_id` is the pixel's own event ID when the funnel captured it, so Meta deduplicates browser and server copies. `event_time`, `action_source` (`website`, `phone_call`, `system_generated`), `event_source_url`, `client_ip_address`, `client_user_agent`, `fbp` passthrough, `fbc` built as `fb.1.<click ms>.<fbclid>`.
- **Normalization + SHA-256 per Meta's rules:** email trimmed/lowercased; phone digits with country code; names and city lowercase letters only; state 2-letter; US zip 5 digits; country ISO-2; external_id hashed.
- **Validator + match score:** blocks raw PII in hashed fields, events older than 7 days, website events without URL or user agent, Purchase without value/currency, bad currency codes; scores match keys 0-10 and says which key adds the most. The score is this repo's own approximation, not Meta's Event Match Quality formula.
- **Graph API adapter:** `POST https://graph.facebook.com/{version}/{pixel_id}/events` with `data`, `test_event_code`, token in the body; `DRY_RUN=1` default; errors mapped to retryable or not.
- **Dead-letter queue + replay:** validation and Graph failures are parked with stage, error and attempt count; `python3 -m capi.replay` rebuilds and resends them, never twice.
- **Webhook doctor:** classifies a delivery log (this run's plus a week of CRM, Meta and SMS history) into wrong content type, bad or stale signature, missing fields, retry duplicates, receiver down, workflow stopped, expired token (code 190), rate limit (429), Purchase params, event too old, weak match keys and an unregistered A2P 10DLC SMS number, each with a fix; plus a Slack alert text.
- **Attribution:** web sessions (UTM, fbclid, gclid) joined to leads, bookings and won deals; first-touch and last-touch revenue by channel, per-contact table with the `fbc` value.
- **n8n template:** Webhook → verify + dedupe (Code) → normalize + hash (Code) → HTTP Request to the Graph API → IF error → dead-letter sheet + Slack.

## How it works
```mermaid
flowchart LR
  F[Opt-in funnel<br/>fbclid, _fbp, UA, pixel event_id] --> CRM[GoHighLevel workflow]
  CRM -->|Custom Webhook, HMAC header| R[Receiver<br/>content type, signature, fields]
  R -->|seen event_id| DUP[200 duplicate]
  R --> M[Map to Lead / Schedule / Purchase]
  M --> H[Normalize + SHA-256]
  H --> V{Validate + match score}
  V -->|errors| DLQ[(Dead-letter queue)]
  V -->|ok| G[Graph API /pixel_id/events<br/>DRY_RUN by default]
  G -->|429, 190, 5xx| DLQ
  DLQ -->|python3 -m capi.replay| M
  G --> S[(SQLite: sent)]
  R --> L[(Delivery log)]
  G --> L
  L --> D[Webhook doctor] --> SL[Slack alert]
  S --> A[Attribution<br/>first vs last touch] --> DB[Sales dashboard]
```

## Stack
Python 3.13 standard library (`http.server`, `hmac`, `hashlib`, `sqlite3`, `urllib`), Meta Conversions API (Graph API), GoHighLevel webhooks, n8n (or Make), Slack, Google Sheets for the n8n dead-letter list. A Vercel + Supabase dashboard would read the `sent` table and the attribution output; it is not part of this repo. The demo page is static HTML/JS; its live panel uses Claude through the shared demo-ai-gateway.

## Repository
| Path | What |
|---|---|
| `capi/demo.py` | Entry point: starts the receiver, sends the sample webhooks over HTTP, replays, runs the doctor and attribution, writes `out/` and `site/data.js` |
| `capi/receiver.py` | HTTP server (`python3 -m capi.receiver`) |
| `capi/processor.py` | Signature check, idempotency, mapping, validation, sending, dead-letter, replay |
| `capi/hashing.py` | Normalization and SHA-256 per Meta's customer information rules |
| `capi/events.py` | CRM event → CAPI event (event_id for dedup, fbc, action_source, custom_data) |
| `capi/validator.py` | Blocking checks and the match score |
| `capi/graph.py` | Graph API adapter (DRY_RUN default) and a scripted client that fails on cue for the demo |
| `capi/store.py` | SQLite tables: received, sent, dead_letter, deliveries |
| `capi/replay.py` | Dead-letter replay CLI |
| `capi/doctor.py` | Delivery-log diagnosis and the Slack alert text |
| `capi/attribution.py` | First-touch / last-touch report |
| `scripts/generate_data.py`, `scripts/build_n8n.py` | Sample data and the n8n template |
| `data/` | Sample CRM webhooks, delivery order, scripted Meta failures, sessions, CRM/SMS delivery history, config |
| `out/` | Last run: `run.json`, `capi.db`, `outbox.jsonl` (exact Graph request bodies), `dead_letter.json`, `doctor_report.md`, `attribution.csv` |
| `index.html`, `app.js`, `engine.js`, `site/data.js`, `guide.js`, `guide.css` | Demo page: event inspector, try-your-own hashing, deliveries + DLQ, doctor, attribution, guided walkthrough; `engine.js` also holds the JS port of the validator |
| `live-capi.js`, `live-panel.js`, `live.js`, `live-config.js` | "Try it with your own data": redaction, path list, offline key-name map, event builder; the panel; the gateway client and its URL setting |
| `n8n/capi-feedback.json` | n8n workflow template (11 nodes) |
| `tests/` | pytest suite; page test in node with a small DOM shim |

## Run it locally
```bash
pip install pytest                        # the code itself uses only the standard library
python3 scripts/generate_data.py          # optional: rebuild the sample data
python3 -m capi.demo                      # writes out/ and site/data.js
python3 -m http.server                    # open http://localhost:8000 (or open index.html directly)
```
The demo runs on a fixed clock (2026-12-30 18:00 UTC) so results repeat. To replay the dead-letter queue of the last run yourself:
```bash
python3 -m capi.replay --now 2026-12-30T18:30:00Z     # uses out/capi.db; 2 items stay open on purpose
```
To run the receiver on its own and send it signed webhooks:
```bash
WEBHOOK_SECRET=change-me PIXEL_ID=000111222333444 python3 -m capi.receiver      # :8787, DRY_RUN by default
```

## Tests
```bash
python3 -m pytest -q                      # 15 passed
node --test tests/page.test.mjs tests/live.test.mjs   # 14 passed
```
Live panel tests (`tests/live.test.mjs`, the page in the DOM shim with `fetch` stubbed): redaction of every personal value (keys, nested addresses, numbers under phone keys, emails and IPs inside strings, IPv6, URL query values) while business names, ids, amounts and times stay; the three page examples leak nothing; the JS validator gives the same errors and warnings as the Python run for every sample event; the demo lead mapped offline produces exactly the Python pipeline's hashes; transforms (ms, text amount, currency, fbclid to fbc, full-name split, URL clean-up), missing paths, a 9-day-old event and a Purchase without currency; invented paths are ignored; the panel offline, with a canned Claude answer (only the redacted text is sent, event built from the original values), with an error answer, with invalid JSON and an oversized payload (no call), and the guided demo played to the end including the live step.
Covered: hashing vectors (`" John.Doe@Example.com "` → sha256 of `john.doe@example.com`, six phone formats incl. UK, names with accents and hyphens, city, state names, ZIP+4, country names); CAPI event shape, event_time, fbc format, unhashed IP/UA/fbp; Purchase requires value and currency (and an ISO code); raw PII, 8-day-old events and website events without user agent are blocked; match score and its explanation; signature rejects a tampered body and a stale timestamp, 415 for the wrong content type, 422 for missing fields; event_id dedupe for CRM retries and for two CRM events with the same Meta event; replay from the dead-letter queue sends the rate-limited event once and keeps the invalid one parked; Graph adapter URL and dry-run body (no token written); doctor classifications for 10 failure kinds; the real HTTP server end to end; first vs last touch; the full demo; n8n JSON structure. The node test loads the page with its scripts, checks that the in-browser SHA-256 and normalization match Python for every sample field, uses the try-your-own box and the replay button, and plays the guided demo.

## Deploy
What a real deployment needs:
1. **Receiver host:** any small Python host (Fly.io, Render, a VPS) or the n8n workflow instead. Env: `WEBHOOK_SECRET`, `PIXEL_ID` (dataset ID per client), `META_ACCESS_TOKEN`, `GRAPH_API_VERSION` (check the current version), `META_TEST_EVENT_CODE` while testing, `DRY_RUN=0` to go live, `CAPI_DB` (or swap SQLite for Supabase/Postgres for a multi-client agency).
2. **Meta:** a System User in Business Manager with access to each client's dataset, a long-lived System User token, Test Events checked in Events Manager before switching off `test_event_code`.
3. **GoHighLevel:** a Custom Webhook action in the lead, appointment and opportunity-won workflows posting JSON with `X-Brightpath-Timestamp` and `X-Brightpath-Signature` headers (GoHighLevel's marketplace-app webhooks use their own signature scheme; adapt the check in `processor.py` if you use those instead of a workflow webhook). Funnel forms need hidden fields for fbclid, `_fbp`, page URL, user agent and the pixel event ID used in `fbq('track', 'Lead', {}, {eventID})`.
4. **n8n option:** import `n8n/capi-feedback.json`; set `WEBHOOK_SECRET`, `META_PIXEL_ID`, `META_ACCESS_TOKEN`, `GRAPH_API_VERSION`, `META_TEST_EVENT_CODE`, `DLQ_SHEET_ID`, `SLACK_ALERTS_CHANNEL`; allow the crypto module in Code nodes (`NODE_FUNCTION_ALLOW_BUILTIN=crypto`) and env access (`N8N_BLOCK_ENV_ACCESS_IN_NODE=false`). Its idempotency uses workflow static data, so move it to a database for production volume.
5. **Schedule:** replay the dead-letter queue every 15 minutes (well inside Meta's 7-day window), run the doctor hourly with the Slack alert, attribution nightly for the dashboard.
6. **Privacy:** only hashed identifiers leave the server; keep the raw payload table on a retention schedule and covered by the client's privacy policy and consent banner.

Known simplifications: one pixel per run; the doctor's Meta error messages are paraphrased samples; attribution is rule-based (no data-driven model) and uses sessions the funnel already logged.

## License
MIT
