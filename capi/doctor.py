"""Webhook doctor: read a delivery log and say, for every failure, what broke and how to fix it."""
from __future__ import annotations

import json
import re
from pathlib import Path

RATE_LIMIT_CODES = {4, 17, 32, 613, 80004}


def _diag(category, severity, title, fix):
    return {"category": category, "severity": severity, "title": title, "fix": fix}


def classify(d: dict, ok_before: set[str]) -> dict:
    src, req, resp = d.get("source"), d.get("request") or {}, d.get("response") or {}
    status = resp.get("status")
    body = resp.get("body") if isinstance(resp.get("body"), dict) else {}
    err = (resp.get("error") or body.get("error") or {}) if isinstance(resp.get("error") or body.get("error"), dict) else {}
    msg = (err.get("message") or json.dumps(body) or "").lower()
    code = err.get("code")
    headers = {k.lower(): v for k, v in (req.get("headers") or {}).items()}

    if src == "sms":
        if "unregistered" in msg or code == 30034:
            return _diag("sms_unregistered", "high", "SMS blocked: sending number not registered for A2P 10DLC",
                         "Carriers block texts from US numbers without an approved A2P 10DLC brand + campaign. Register (or finish vetting) "
                         "the brand and campaign in the CRM's phone settings, attach this number to it, and pause the SMS step until it is approved; "
                         "send the confirmation by email meanwhile.")
        return _diag("sms_failed", "medium", "SMS step failed", "Check the CRM workflow's SMS step history and the carrier error code.")
    if src == "workflow":
        return _diag("workflow_stopped", "high", "CRM workflow stopped sending webhooks",
                     "The workflow was unpublished or its trigger filter changed. Re-publish it and replay the missed contacts from the CRM "
                     "(bulk action -> add to workflow), then compare counts with the CRM report.")
    if status is None or (isinstance(status, int) and status >= 500) or "connection refused" in msg or "timeout" in msg and status is None:
        return _diag("receiver_down", "high", "Receiver unreachable or erroring",
                     "The endpoint did not answer (deploy, crash or timeout). The CRM retries a few times and then gives up: check the uptime monitor, "
                     "fix the receiver, then re-send the failed deliveries from the CRM's webhook history.")
    if status == 415 or (src == "crm_webhook" and headers.get("content-type") and not headers["content-type"].startswith("application/json")):
        return _diag("wrong_content_type", "high", f"Wrong Content-Type ({headers.get('content-type', 'none')})",
                     "The webhook action sends form data. In the CRM workflow's Custom Webhook action set the body to JSON / Content-Type "
                     "application/json (in n8n or Make: HTTP request body type JSON).")
    if status == 401:
        reason = body.get("error", "")
        if reason == "stale_timestamp":
            return _diag("stale_timestamp", "medium", "Signature timestamp too old",
                         "Delivery was replayed or queued more than 5 minutes. Check the sender's clock (NTP) or re-send from the CRM, which signs again.")
        return _diag("bad_signature", "high", "Signature check failed",
                     "The shared secret in the CRM webhook header and WEBHOOK_SECRET on the receiver differ (usually rotated on one side only), "
                     "or something rewrote the body in transit. Update the secret in both places; never turn the check off.")
    if status == 422:
        fields = body.get("fields") or []
        return _diag("missing_fields", "high", f"Required fields missing: {', '.join(fields) or 'unknown'}",
                     "The webhook body template lost these fields (often after the workflow was copied to a new sub-account). "
                     "Re-map {{contact.id}}, {{event_id}} and the timestamp in the Custom Webhook action.")
    if src == "crm_webhook" and status == 200 and body.get("status") == "duplicate":
        if d.get("event_id") in ok_before and (d.get("attempt") or 1) > 1:
            return _diag("retry_duplicate", "low", "CRM retried an event that was already processed",
                         "The first delivery succeeded but the CRM did not get the answer in time and retried. Idempotency by event id stopped a "
                         "double send. Keep the handler fast (answer first, process in the background) to cut retries.")
        return _diag("duplicate", "low", "Same event delivered twice", "Two workflows or two triggers fire for the same contact. Harmless here (deduplicated); "
                     "remove the extra trigger to keep the CRM tidy.")
    if src == "capi":
        if code == 190 or "access token" in msg and ("expired" in msg or "session" in msg):
            return _diag("expired_token", "high", "Meta access token expired or revoked",
                         "Generate a System User access token in Business Manager (does not expire like a personal token), give the system user "
                         "access to this dataset/pixel, put it in META_ACCESS_TOKEN, then replay the dead-letter queue.")
        if status == 429 or code in RATE_LIMIT_CODES:
            return _diag("rate_limited", "medium", "Meta rate limit hit",
                         "Too many calls in a short time. Back off with exponential retry (respect Retry-After), batch events (up to 1,000 per "
                         "request) instead of one call per event; failed events are in the dead-letter queue, so replay them later.")
        if "value" in msg or "currency" in msg:
            return _diag("purchase_params", "high", "Purchase sent without value or currency",
                         "Map the opportunity value and the location's currency into the webhook, or set a default currency in the mapping.")
        if "event_time" in msg or "too old" in msg or "more than 7 days" in msg:
            return _diag("event_too_old", "medium", "Event older than 7 days",
                         "Meta drops events older than 7 days. Send in real time and replay the dead-letter queue the same day.")
        if status == 200:
            return _diag("ok", "none", "Delivered to Meta", "")
    if status == 202 and body.get("status") == "dead_lettered":
        stage, e = body.get("stage"), body.get("error", "")
        if stage == "validate":
            if "value" in e or "currency" in e:
                return _diag("purchase_params", "high", "Purchase held: value or currency missing",
                             "The CRM opportunity has no value or currency. Fill the opportunity value and set the location currency, then replay.")
            if "days old" in e:
                return _diag("event_too_old", "medium", "Event too old for Meta", "Meta rejects events older than 7 days; this one cannot be sent. Find why it was delayed.")
            if "event_source_url" in e or "client_user_agent" in e:
                return _diag("missing_web_params", "high", "Website event missing URL or user agent",
                             "Pass the page URL and the browser user agent from the form (hidden fields) into the webhook.")
            return _diag("invalid_event", "high", "Event failed validation", e)
        return _diag("parked_for_replay", "low", "Parked in the dead-letter queue", f"Meta call failed ({e}); see the Meta error on the line above. Replay once fixed.")
    if status in (200, 201, 202):
        if body.get("status") == "ignored":
            return _diag("ignored", "none", "Not sent on purpose", body.get("reason", ""))
        weak = (body.get("validation") or {}).get("match", {})
        if weak and weak.get("score", 10) < 4:
            return _diag("weak_match", "medium", f"Sent, but weak match keys ({weak['score']}/10)",
                         "Meta can match few people from this event. " + weak.get("explanation", ""))
        return _diag("ok", "none", "OK", "")
    return _diag("unknown", "medium", f"Unrecognized failure (HTTP {status})", "Open the raw request and response below.")


def diagnose(deliveries: list[dict]) -> list[dict]:
    ok_before, out = set(), []
    for d in deliveries:
        res = classify(d, ok_before)
        status = (d.get("response") or {}).get("status")
        body = (d.get("response") or {}).get("body")
        if d.get("event_id") and isinstance(status, int) and 200 <= status < 300 and not (isinstance(body, dict) and body.get("status") == "duplicate"):
            ok_before.add(d["event_id"])
        out.append({**{k: d.get(k) for k in ("at", "source", "event_id", "attempt", "note")},
                    "status": status, **res})
    return out


def load_history(path: Path | str) -> list[dict]:
    return [json.loads(l) for l in Path(path).read_text().splitlines() if l.strip()]


def summary(diags: list[dict]) -> dict:
    out = {}
    for d in diags:
        if d["category"] not in ("ok", "ignored", "parked_for_replay"):
            out[d["category"]] = out.get(d["category"], 0) + 1
    return out


def slack_text(diags: list[dict]) -> str:
    bad = [d for d in diags if d["severity"] == "high"]
    lines = [f":rotating_light: {len(bad)} high-severity delivery problems"]
    seen = set()
    for d in bad:
        if d["category"] in seen:
            continue
        seen.add(d["category"])
        lines.append(f"• {d['title']}: {re.sub(r'\s+', ' ', d['fix'])[:180]}")
    return "\n".join(lines)
