"""Validate a CAPI event before sending and give it a match-quality style score.

The score is this repo's own approximation, built to explain *why* an event matches poorly. It is
not Meta's Event Match Quality formula (Meta does not publish it); the weights follow Meta's guidance
that email, phone, external_id, fbc and IP + user agent carry most of the matching power.
"""
from __future__ import annotations

import re

from .hashing import is_hashed

HASHED_KEYS = ("em", "ph", "fn", "ln", "ct", "st", "zp", "country", "external_id")
MAX_AGE_S = 7 * 24 * 3600  # Meta rejects events older than 7 days

# key or key group -> (weight, label, how to get it)
WEIGHTS = [
    (("em",), 3.0, "email", "map the contact's email into the webhook body"),
    (("ph",), 2.5, "phone", "ask for phone on the form and map it, with country code"),
    (("fbc",), 1.5, "click ID (fbc)", "capture fbclid from the landing page URL in a hidden form field"),
    (("external_id",), 1.0, "external_id", "send the CRM contact id (hashed)"),
    (("client_ip_address", "client_user_agent"), 0.75, "IP + user agent", "capture both on the form submit"),
    (("fbp",), 0.5, "browser ID (fbp)", "read the _fbp cookie into a hidden form field"),
    (("fn", "ln"), 0.5, "first + last name", "map first and last name"),
    (("ct", "st", "zp"), 0.25, "city, state, zip", "map the address fields"),
]


def score(user_data: dict) -> dict:
    total, have, missing = 0.0, [], []
    for keys, w, label, fix in WEIGHTS:
        if all(user_data.get(k) for k in keys):
            total += w
            have.append(label)
        else:
            missing.append({"key": label, "adds": w, "fix": fix})
    total = round(total, 2)
    grade = "Great" if total >= 8 else "Good" if total >= 6 else "OK" if total >= 4 else "Poor"
    missing.sort(key=lambda m: -m["adds"])
    expl = f"{grade} ({total}/10): has {', '.join(have) or 'nothing'}."
    if missing:
        expl += f" Biggest gain: add {missing[0]['key']} (+{missing[0]['adds']})."
    return {"score": total, "grade": grade, "have": have, "missing": missing, "explanation": expl}


def validate(ev: dict, now_unix: int) -> dict:
    errors, warnings = [], []
    if ev.get("event_name") not in ("Lead", "Schedule", "Purchase", "CompleteRegistration", "Contact", "SubmitApplication"):
        errors.append(f"event_name {ev.get('event_name')!r} is not a standard event in this mapping")
    t = ev.get("event_time")
    if not isinstance(t, int):
        errors.append("event_time must be a unix timestamp in seconds")
    else:
        if now_unix - t > MAX_AGE_S:
            errors.append(f"event_time is {(now_unix - t) // 86400} days old; Meta rejects events older than 7 days")
        if t - now_unix > 60:
            errors.append("event_time is in the future")
    if not ev.get("event_id"):
        warnings.append("no event_id: browser and server copies of this event cannot be deduplicated")
    src = ev.get("action_source")
    if src not in ("website", "system_generated", "phone_call", "email", "chat", "physical_store", "app", "business_messaging", "other"):
        errors.append(f"action_source {src!r} is not valid")
    if src == "website":
        if not ev.get("event_source_url"):
            errors.append("website events need event_source_url")
        if not ev.get("user_data", {}).get("client_user_agent"):
            errors.append("website events need client_user_agent")
    cd = ev.get("custom_data") or {}
    if ev.get("event_name") == "Purchase":
        if cd.get("value") is None:
            errors.append("Purchase requires custom_data.value")
        if not cd.get("currency"):
            errors.append("Purchase requires custom_data.currency")
        elif not re.match(r"^[A-Z]{3}$", cd["currency"]):
            errors.append(f"currency {cd['currency']!r} is not a 3-letter ISO 4217 code")
    ud = ev.get("user_data") or {}
    for k in HASHED_KEYS:
        for v in ud.get(k) or []:
            if not is_hashed(v):
                errors.append(f"user_data.{k} is not a SHA-256 hash (raw PII must never be sent)")
    if not any(ud.get(k) for k in ("em", "ph", "external_id", "fbc", "fbp", "client_ip_address")):
        errors.append("no customer information parameters: Meta cannot match this event")
    s = score(ud)
    if s["score"] < 4:
        warnings.append(f"weak match keys: {s['explanation']}")
    return {"ok": not errors, "errors": errors, "warnings": warnings, "match": s}
