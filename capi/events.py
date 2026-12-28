"""Map CRM webhook events (GoHighLevel-like payloads) to Meta Conversions API server events."""
from __future__ import annotations

from datetime import datetime, timezone

from .hashing import hash_user_data, normalize_contact

# CRM event -> Meta standard event
EVENT_MAP = {
    "lead.created": "Lead",
    "appointment.booked": "Schedule",
    "deal.won": "Purchase",
}


class Skip(Exception):
    """Event is valid but should not be sent (for example a cancelled appointment)."""


def to_unix(iso: str) -> int:
    return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(timezone.utc).timestamp())


def make_fbc(fbclid: str | None, clicked_at: str | None, existing: str | None = None) -> str | None:
    """fbc = fb.1.<click time in ms>.<fbclid>. A real _fbc cookie, when the form captured it, wins."""
    if existing:
        return existing
    if not fbclid or not clicked_at:
        return None
    return f"fb.1.{to_unix(clicked_at) * 1000}.{fbclid}"


def event_id_for(crm: dict, meta_name: str) -> str:
    """Same id the browser pixel used, so Meta deduplicates browser + server copies of one event."""
    a = crm.get("attribution") or {}
    if meta_name == "Lead" and a.get("pixel_event_id"):
        return a["pixel_event_id"]
    if meta_name == "Schedule" and (crm.get("appointment") or {}).get("pixel_event_id"):
        return crm["appointment"]["pixel_event_id"]
    if meta_name == "Purchase":
        return f"purchase_{(crm.get('opportunity') or {}).get('id')}"
    return f"{meta_name.lower()}_{crm['contact']['id']}"


def build_event(crm: dict) -> dict:
    kind = crm.get("type")
    if kind not in EVENT_MAP:
        raise Skip(f"no Meta event mapped for {kind!r}")
    name = EVENT_MAP[kind]
    a = crm.get("attribution") or {}
    if name == "Schedule" and (crm.get("appointment") or {}).get("status") == "cancelled":
        raise Skip("appointment was cancelled")

    normalized = normalize_contact(crm["contact"])
    user = hash_user_data(normalized)
    for src, dst in (("ip", "client_ip_address"), ("user_agent", "client_user_agent"), ("fbp", "fbp")):
        if a.get(src):
            user[dst] = a[src]
    fbc = make_fbc(a.get("fbclid"), a.get("landing_at"), a.get("fbc"))
    if fbc:
        user["fbc"] = fbc

    if name == "Lead":
        source = "website"
    elif name == "Schedule":
        source = "website" if crm["appointment"].get("source") == "booking_widget" else "phone_call"
    else:
        source = "system_generated"

    ev = {
        "event_name": name,
        "event_time": to_unix(crm["timestamp"]),
        "event_id": event_id_for(crm, name),
        "action_source": source,
        "user_data": user,
        "custom_data": {},
    }
    if source == "website":
        ev["event_source_url"] = a.get("landing_page") or (crm.get("appointment") or {}).get("page_url")
        ev["event_source_url"] = ev["event_source_url"] or None
    if name == "Purchase":
        opp = crm.get("opportunity") or {}
        if opp.get("value") is not None:
            ev["custom_data"]["value"] = float(opp["value"])
        if opp.get("currency"):
            ev["custom_data"]["currency"] = str(opp["currency"]).upper()
        ev["custom_data"]["content_name"] = opp.get("name")
    elif name == "Lead":
        ev["custom_data"]["lead_event_source"] = "Brightpath funnel"
        if crm.get("form"):
            ev["custom_data"]["content_name"] = crm["form"]
    elif name == "Schedule":
        ev["custom_data"]["content_name"] = crm["appointment"].get("calendar")
    ev["custom_data"] = {k: v for k, v in ev["custom_data"].items() if v is not None}
    return {"event": ev, "normalized": normalized}
