"""First-touch / last-touch attribution: join web sessions (UTM, fbclid) to leads, bookings and won deals."""
from __future__ import annotations

import csv
from pathlib import Path

from .events import make_fbc


def channel(s: dict) -> str:
    src, med = (s.get("utm_source") or "").lower(), (s.get("utm_medium") or "").lower()
    if s.get("fbclid") or src in ("facebook", "fb", "instagram", "ig"):
        return "Meta ads" if med in ("paid_social", "cpc", "paid", "") or s.get("fbclid") else "Meta organic"
    if s.get("gclid") or (src == "google" and med == "cpc"):
        return "Google ads"
    if src == "google" and med == "organic":
        return "Google organic"
    if med == "email":
        return "Email"
    if not src:
        return "Direct"
    return f"{src} / {med}"


def read_sessions(path: Path | str) -> list[dict]:
    with open(path) as f:
        return list(csv.DictReader(f))


def attribute(sessions: list[dict], crm_events: list[dict]) -> dict:
    by_contact: dict[str, list[dict]] = {}
    for s in sorted(sessions, key=lambda x: x["ts"]):
        by_contact.setdefault(s["contact_id"], []).append(s)

    contacts: dict[str, dict] = {}
    for e in sorted(crm_events, key=lambda x: x["timestamp"]):
        cid = e["contact"]["id"]
        c = contacts.setdefault(cid, {"contact_id": cid, "name": f"{e['contact'].get('first_name', '').strip()} {e['contact'].get('last_name', '').strip()}".strip(),
                                      "lead_at": None, "booked": False, "won_value": 0.0})
        if e["type"] == "lead.created" and not c["lead_at"]:
            c["lead_at"] = e["timestamp"]
        elif e["type"] == "appointment.booked" and (e.get("appointment") or {}).get("status") != "cancelled":
            c["booked"] = True
        elif e["type"] == "deal.won":
            c["won_value"] += float((e.get("opportunity") or {}).get("value") or 0)

    rows = []
    for cid, c in contacts.items():
        touches = by_contact.get(cid, [])
        before = [s for s in touches if not c["lead_at"] or s["ts"] <= c["lead_at"].replace("Z", "")] or touches
        first, last = (before[0], before[-1]) if before else (None, None)
        fb = next((s for s in reversed(before) if s.get("fbclid")), None)
        rows.append({**c, "touches": len(touches),
                     "first_touch": channel(first) if first else "Unknown", "first_campaign": (first or {}).get("utm_campaign") or "-",
                     "last_touch": channel(last) if last else "Unknown", "last_campaign": (last or {}).get("utm_campaign") or "-",
                     "fbc": make_fbc(fb["fbclid"], fb["ts"] + "Z") if fb else None})

    def roll(key):
        agg = {}
        for r in rows:
            a = agg.setdefault(r[key], {"channel": r[key], "leads": 0, "booked": 0, "won": 0, "revenue": 0.0})
            a["leads"] += 1 if r["lead_at"] else 0
            a["booked"] += 1 if r["booked"] else 0
            a["won"] += 1 if r["won_value"] else 0
            a["revenue"] = round(a["revenue"] + r["won_value"], 2)
        return sorted(agg.values(), key=lambda x: (-x["revenue"], -x["leads"]))

    return {"contacts": rows, "first_touch": roll("first_touch"), "last_touch": roll("last_touch")}
