# Webhook doctor report

37 deliveries read; problems: workflow_stopped 1, receiver_down 1, retry_duplicate 2, bad_signature 2, sms_unregistered 1, purchase_params 2, weak_match 1, rate_limited 1, event_too_old 1, expired_token 1, wrong_content_type 1, missing_fields 1

## 2026-12-24T09:40:00Z · workflow · - · CRM workflow stopped sending webhooks
Severity: high

The workflow was unpublished or its trigger filter changed. Re-publish it and replay the missed contacts from the CRM (bulk action -> add to workflow), then compare counts with the CRM report.

## 2026-12-26T03:12:00Z · crm_webhook · evt_0931_lead · Receiver unreachable or erroring
Severity: high

The endpoint did not answer (deploy, crash or timeout). The CRM retries a few times and then gives up: check the uptime monitor, fix the receiver, then re-send the failed deliveries from the CRM's webhook history.

## 2026-12-26T14:05:10Z · crm_webhook · evt_0950_lead · CRM retried an event that was already processed
Severity: low

The first delivery succeeded but the CRM did not get the answer in time and retried. Idempotency by event id stopped a double send. Keep the handler fast (answer first, process in the background) to cut retries.

## 2026-12-26T16:20:00Z · crm_webhook · evt_0957_lead · Signature check failed
Severity: high

The shared secret in the CRM webhook header and WEBHOOK_SECRET on the receiver differ (usually rotated on one side only), or something rewrote the body in transit. Update the secret in both places; never turn the check off.

## 2026-12-27T08:00:00Z · sms · apt_6990 · SMS blocked: sending number not registered for A2P 10DLC
Severity: high

Carriers block texts from US numbers without an approved A2P 10DLC brand + campaign. Register (or finish vetting) the brand and campaign in the CRM's phone settings, attach this number to it, and pause the SMS step until it is approved; send the confirmation by email meanwhile.

## 2026-12-27T11:30:00Z · capi · purchase_opp_4980 · Purchase sent without value or currency
Severity: high

Map the opportunity value and the location's currency into the webhook, or set a default currency in the mapping.

## 2026-12-28T10:02:00Z · crm_webhook · evt_0988_lead · Sent, but weak match keys (0.5/10)
Severity: medium

Meta can match few people from this event. Poor (0.5/10): has browser ID (fbp). Biggest gain: add email (+3.0).

## 2026-12-30T18:02:00Z · crm_webhook · evt_1002_lead · CRM retried an event that was already processed
Severity: low

The first delivery succeeded but the CRM did not get the answer in time and retried. Idempotency by event id stopped a double send. Keep the handler fast (answer first, process in the background) to cut retries.

## 2026-12-30T18:03:30Z · capi · schedule_c_1004 · Meta rate limit hit
Severity: medium

Too many calls in a short time. Back off with exponential retry (respect Retry-After), batch events (up to 1,000 per request) instead of one call per event; failed events are in the dead-letter queue, so replay them later.

## 2026-12-30T18:03:30Z · crm_webhook · evt_1004_appt · Parked in the dead-letter queue
Severity: low

Meta call failed (HTTP 429 code 4: Application request limit reached); see the Meta error on the line above. Replay once fixed.

## 2026-12-30T18:04:30Z · crm_webhook · evt_1006_lead · Event too old for Meta
Severity: medium

Meta rejects events older than 7 days; this one cannot be sent. Find why it was delayed.

## 2026-12-30T18:05:00Z · capi · lead.c_1007.1798633800 · Meta access token expired or revoked
Severity: high

Generate a System User access token in Business Manager (does not expire like a personal token), give the system user access to this dataset/pixel, put it in META_ACCESS_TOKEN, then replay the dead-letter queue.

## 2026-12-30T18:05:00Z · crm_webhook · evt_1007_lead · Parked in the dead-letter queue
Severity: low

Meta call failed (HTTP 400 code 190: Error validating access token: Session has expired); see the Meta error on the line above. Replay once fixed.

## 2026-12-30T18:07:00Z · crm_webhook · evt_1003_won · Purchase held: value or currency missing
Severity: high

The CRM opportunity has no value or currency. Fill the opportunity value and set the location currency, then replay.

## 2026-12-30T18:07:30Z · crm_webhook · - · Signature check failed
Severity: high

The shared secret in the CRM webhook header and WEBHOOK_SECRET on the receiver differ (usually rotated on one side only), or something rewrote the body in transit. Update the secret in both places; never turn the check off.

## 2026-12-30T18:08:00Z · crm_webhook · - · Wrong Content-Type (application/x-www-form-urlencoded)
Severity: high

The webhook action sends form data. In the CRM workflow's Custom Webhook action set the body to JSON / Content-Type application/json (in n8n or Make: HTTP request body type JSON).

## 2026-12-30T18:08:30Z · crm_webhook · - · Required fields missing: event_id, contact.id
Severity: high

The webhook body template lost these fields (often after the workflow was copied to a new sub-account). Re-map {{contact.id}}, {{event_id}} and the timestamp in the Custom Webhook action.
