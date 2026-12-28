"""Write the fictional sample data for Brightpath Media's client "Coastline Smile Studio".

All people, emails, phones (555-01xx), IPs (documentation ranges), click IDs and the pixel ID are made up.
  data/crm_events/*.json          GoHighLevel-like webhook payloads
  data/deliveries.json            the order the demo sends them in, incl. a retry, a tampered body, a wrong content type
  data/graph_failures.json        scripted Meta API failures for the demo (429, expired token)
  data/sessions.csv               web sessions with UTMs and fbclid, for attribution
  data/crm_webhook_history.jsonl  older delivery history from the CRM and SMS logs, for the webhook doctor
  data/config.json                demo settings
"""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data"
LOC = {"id": "loc_bp_coastline", "name": "Coastline Smile Studio (fictional client of Brightpath Media)"}
UA_IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Mobile/15E148 Safari/604.1"
UA_WIN = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
PAGE = "https://coastline-smile.example/offer/whitening"
PAGE2 = "https://coastline-smile.example/new-patient"


def contact(cid, fn, ln, email=None, phone=None, city=None, state=None, zip_=None, country="US"):
    return {"id": cid, "first_name": fn, "last_name": ln, "email": email, "phone": phone,
            "city": city, "state": state, "postal_code": zip_, "country": country}


C = {
    "c_1001": contact("c_1001", " John ", "Doe", " John.Doe@Example.com ", "(619) 555-0101", "San Diego", "CA", "92101-1234"),
    "c_1002": contact("c_1002", "Maria", "Chen", "maria.chen@example.org", None, "Chula Vista", "CA", "91910"),
    "c_1003": contact("c_1003", "Sam", "Patel", "sam.patel@example.net", "+1 858-555-0103", "La Jolla", "CA", "92037"),
    "c_1004": contact("c_1004", "Ana", "Ruiz", "ana.ruiz@example.com", "619.555.0104", "San Diego", "CA", "92103"),
    "c_1005": contact("c_1005", "José", "Álvarez-Ortiz", None, "+1 (760) 555-0105", "Oceanside", "California", "92054"),
    "c_1006": contact("c_1006", "Kim", "Lee", "kim.lee@example.com", None, None, None, None),
    "c_1007": contact("c_1007", "Dana", "Brooks", "dana.brooks@example.com", "6195550107", "El Cajon", "CA", "92020"),
    "c_1008": contact("c_1008", "Chris", "Young", "chris.young@example.com", None, "Santee", "CA", "92071"),
}


def attr(fbclid=None, landing=None, fbp=None, ip=None, ua=None, page=None, pixel_event_id=None, **utm):
    a = {"fbclid": fbclid, "landing_at": landing, "fbp": fbp, "ip": ip, "user_agent": ua,
         "landing_page": page, "pixel_event_id": pixel_event_id, **utm}
    return {k: v for k, v in a.items() if v}


EVENTS = {
    "evt_1001_lead": {"type": "lead.created", "timestamp": "2026-12-27T17:00:11Z", "contact": C["c_1001"], "form": "Whitening offer form",
                      "attribution": attr("IwAR1demoJohnDoe", "2026-12-27T16:58:00Z", "fb.1.1798387000000.1122334455", "203.0.113.10",
                                          UA_IPHONE, PAGE, "lead.c_1001.1798390811", utm_source="facebook", utm_medium="paid_social", utm_campaign="dec_whitening")},
    "evt_1001_appt": {"type": "appointment.booked", "timestamp": "2026-12-27T17:06:40Z", "contact": C["c_1001"],
                      "attribution": attr("IwAR1demoJohnDoe", "2026-12-27T16:58:00Z", "fb.1.1798387000000.1122334455", "203.0.113.10", UA_IPHONE, PAGE),
                      "appointment": {"id": "apt_7001", "calendar": "New patient consult", "start": "2027-01-04T17:00:00Z",
                                      "status": "booked", "source": "booking_widget", "page_url": PAGE + "/book", "pixel_event_id": "schedule.c_1001.1798391200"}},
    "evt_1001_won": {"type": "deal.won", "timestamp": "2026-12-29T22:15:00Z", "contact": C["c_1001"],
                     "opportunity": {"id": "opp_5001", "name": "Whitening + cleaning package", "value": 1800, "currency": "usd", "pipeline": "Patients"}},
    "evt_1002_lead": {"type": "lead.created", "timestamp": "2026-12-28T15:20:30Z", "contact": C["c_1002"], "form": "Whitening offer form",
                      "attribution": attr(None, None, "fb.1.1798470600000.9988776655", "198.51.100.22", UA_WIN, PAGE, "lead.c_1002.1798471230",
                                          utm_source="instagram", utm_medium="social", utm_campaign="profile_link")},
    "evt_1003_lead": {"type": "lead.created", "timestamp": "2026-12-28T19:00:05Z", "contact": C["c_1003"], "form": "New patient form",
                      "attribution": attr(None, None, "fb.1.1798484400000.5566778899", "203.0.113.33", UA_WIN, PAGE2, "lead.c_1003.1798484405",
                                          utm_source="google", utm_medium="cpc", utm_campaign="brand_search", gclid="Cj0demoSamPatel")},
    "evt_1003_won": {"type": "deal.won", "timestamp": "2026-12-30T16:40:00Z", "contact": C["c_1003"],
                     "opportunity": {"id": "opp_5003", "name": "Invisalign starter", "value": 2400, "currency": None, "pipeline": "Patients"}},
    "evt_1004_lead": {"type": "lead.created", "timestamp": "2026-12-29T14:10:00Z", "contact": C["c_1004"], "form": "New patient form",
                      "attribution": attr("IwAR1demoAnaRuiz", "2026-12-29T14:00:00Z", "fb.1.1798552800000.4433221100", "198.51.100.41", UA_IPHONE, PAGE2,
                                          "lead.c_1004.1798553400", utm_source="facebook", utm_medium="paid_social", utm_campaign="new_patient_offer")},
    "evt_1004_appt": {"type": "appointment.booked", "timestamp": "2026-12-29T16:30:00Z", "contact": C["c_1004"],
                      "appointment": {"id": "apt_7004", "calendar": "New patient consult", "start": "2027-01-05T18:00:00Z",
                                      "status": "booked", "source": "manual"}},
    "evt_1005_lead": {"type": "lead.created", "timestamp": "2026-12-30T17:45:00Z", "contact": C["c_1005"], "form": "New patient form",
                      "attribution": attr("IwAR1demoJoseAlvarez", "2026-12-30T17:40:00Z", None, "203.0.113.55", UA_IPHONE, PAGE2,
                                          "lead.c_1005.1798652700", utm_source="facebook", utm_medium="paid_social", utm_campaign="new_patient_offer")},
    "evt_1006_lead": {"type": "lead.created", "timestamp": "2026-12-20T10:00:00Z", "contact": C["c_1006"], "form": "Newsletter import",
                      "attribution": attr(None, None, None, None, None, PAGE, None, utm_source="newsletter", utm_medium="email", utm_campaign="dec_news")},
    "evt_1007_lead": {"type": "lead.created", "timestamp": "2026-12-30T12:30:00Z", "contact": C["c_1007"], "form": "Whitening offer form",
                      "attribution": attr("IwAR1demoDanaBrooks", "2026-12-30T12:25:00Z", "fb.1.1798633500000.1212121212", "198.51.100.70", UA_WIN, PAGE,
                                          "lead.c_1007.1798633800", utm_source="facebook", utm_medium="paid_social", utm_campaign="dec_whitening")},
    "evt_1008_lead": {"type": "lead.created", "timestamp": "2026-12-29T09:00:00Z", "contact": C["c_1008"], "form": "New patient form",
                      "attribution": attr(None, None, None, "203.0.113.80", UA_WIN, PAGE2, "lead.c_1008.1798536000", utm_source="google", utm_medium="organic")},
    "evt_1008_appt": {"type": "appointment.booked", "timestamp": "2026-12-29T09:20:00Z", "contact": C["c_1008"],
                      "appointment": {"id": "apt_7008", "calendar": "New patient consult", "start": "2027-01-06T17:00:00Z",
                                      "status": "cancelled", "source": "booking_widget", "page_url": PAGE2 + "/book"}},
    "evt_1009_lead": {"type": "lead.created", "timestamp": "2026-12-30T17:50:00Z", "contact": contact("c_1009", "Pat", "Gray", "pat.gray@example.com", None),
                      "attribution": attr(None, None, None, "203.0.113.90", UA_WIN, PAGE2, "lead.c_1009.1798653000")},
    "evt_1010_lead": {"type": "lead.created", "timestamp": "2026-12-30T17:52:00Z", "contact": contact("c_1010", "Lee", "Park", "lee.park@example.com", None),
                      "attribution": attr(None, None, None, "203.0.113.91", UA_WIN, PAGE2, "lead.c_1010.1798653120")},
    "evt_1011_lead": {"type": "lead.created", "timestamp": "2026-12-30T17:55:00Z", "contact": {"first_name": "No", "last_name": "Id", "email": "no.id@example.com"}},
}

DELIVERIES = [
    {"event": "evt_1001_lead"}, {"event": "evt_1001_appt"},
    {"event": "evt_1002_lead"}, {"event": "evt_1002_lead", "attempt": 2, "note": "CRM retried after a slow answer"},
    {"event": "evt_1003_lead"}, {"event": "evt_1004_lead"}, {"event": "evt_1004_appt"},
    {"event": "evt_1005_lead"}, {"event": "evt_1006_lead", "note": "contact imported late from a CSV"},
    {"event": "evt_1007_lead"}, {"event": "evt_1008_lead"}, {"event": "evt_1008_appt"},
    {"event": "evt_1001_won"}, {"event": "evt_1003_won"},
    {"event": "evt_1009_lead", "tamper": True, "note": "body changed after signing"},
    {"event": "evt_1010_lead", "content_type": "application/x-www-form-urlencoded", "note": "webhook action set to form data"},
    {"event": "evt_1011_lead", "note": "workflow copied to a new sub-account, contact id not mapped"},
]

GRAPH_FAILURES = {
    "schedule_c_1004": [{"status": 429, "code": 4, "message": "Application request limit reached"}],
    "lead.c_1007.1798633800": [{"status": 400, "code": 190, "message": "Error validating access token: Session has expired"}],
}

SESSIONS = [
    ("c_1001", "2026-12-20T18:00:00", "google", "organic", "", "", "", "https://coastline-smile.example/blog/whitening-cost"),
    ("c_1001", "2026-12-27T16:58:00", "facebook", "paid_social", "dec_whitening", "IwAR1demoJohnDoe", "", PAGE),
    ("c_1002", "2026-12-28T15:10:00", "instagram", "social", "profile_link", "", "", PAGE),
    ("c_1003", "2026-12-22T10:00:00", "facebook", "paid_social", "dec_whitening", "IwAR1demoSamPatelA", "", PAGE),
    ("c_1003", "2026-12-28T18:50:00", "google", "cpc", "brand_search", "", "Cj0demoSamPatel", PAGE2),
    ("c_1004", "2026-12-29T14:00:00", "facebook", "paid_social", "new_patient_offer", "IwAR1demoAnaRuiz", "", PAGE2),
    ("c_1005", "2026-12-30T17:40:00", "facebook", "paid_social", "new_patient_offer", "IwAR1demoJoseAlvarez", "", PAGE2),
    ("c_1006", "2026-12-19T09:00:00", "newsletter", "email", "dec_news", "", "", PAGE),
    ("c_1007", "2026-12-30T12:25:00", "facebook", "paid_social", "dec_whitening", "IwAR1demoDanaBrooks", "", PAGE),
    ("c_1008", "2026-12-29T08:50:00", "google", "organic", "", "", "", PAGE2),
]


def hist(at, source, event_id, attempt, status, body=None, headers=None, error=None, note=None):
    resp = {"status": status, "body": body or {}}
    if error:
        resp["error"] = error
    return {"at": at, "source": source, "event_id": event_id, "attempt": attempt,
            "request": {"headers": headers or {"content-type": "application/json"}}, "response": resp, "note": note}


HISTORY = [
    hist("2026-12-24T09:40:00Z", "workflow", None, 1, None, error={"message": "Workflow 'New lead -> CAPI' unpublished after an edit; 0 webhooks for 18 h"},
         note="from the CRM workflow audit log"),
    hist("2026-12-26T03:12:00Z", "crm_webhook", "evt_0931_lead", 3, None, error={"message": "connection refused"}, note="receiver redeploy"),
    hist("2026-12-26T14:05:00Z", "crm_webhook", "evt_0950_lead", 1, 200, {"status": "sent"}, note="answered after 12.4 s; CRM timeout is 10 s"),
    hist("2026-12-26T14:05:10Z", "crm_webhook", "evt_0950_lead", 2, 200, {"status": "duplicate", "event_id": "evt_0950_lead"}, note="CRM retry"),
    hist("2026-12-26T16:20:00Z", "crm_webhook", "evt_0957_lead", 1, 401, {"error": "bad_signature"}, note="secret rotated in the CRM only"),
    hist("2026-12-27T08:00:00Z", "sms", "apt_6990", 1, 400, error={"code": 30034, "message": "Message from an unregistered number (A2P 10DLC)"},
         note="appointment reminder SMS"),
    hist("2026-12-27T11:30:00Z", "capi", "purchase_opp_4980", 1, 400, error={"code": 100, "message": "Invalid parameter: value and currency are required for Purchase"},
         note="sent by an older Make scenario"),
    hist("2026-12-28T10:02:00Z", "crm_webhook", "evt_0988_lead", 1, 200,
         {"status": "sent", "validation": {"match": {"score": 0.5, "explanation": "Poor (0.5/10): has browser ID (fbp). Biggest gain: add email (+3.0)."}}},
         note="lead from a quiz funnel that only passes the cookie"),
]

CONFIG = {
    "agency": "Brightpath Media (fictional)",
    "client": "Coastline Smile Studio (fictional)",
    "pixel_id": "000111222333444",
    "test_event_code": "TEST48213",
    "webhook_secret": "demo-secret-not-a-real-key",
    "now": "2026-12-30T18:00:00Z",
}


def main():
    (D / "crm_events").mkdir(parents=True, exist_ok=True)
    for eid, e in EVENTS.items():
        payload = {"event_id": eid, **e, "location": LOC}
        if eid == "evt_1011_lead":
            payload.pop("event_id")
        (D / "crm_events" / f"{eid}.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    (D / "deliveries.json").write_text(json.dumps(DELIVERIES, indent=2))
    (D / "graph_failures.json").write_text(json.dumps(GRAPH_FAILURES, indent=2))
    (D / "config.json").write_text(json.dumps(CONFIG, indent=2))
    with open(D / "sessions.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["contact_id", "ts", "utm_source", "utm_medium", "utm_campaign", "fbclid", "gclid", "landing_page"])
        w.writerows(SESSIONS)
    (D / "crm_webhook_history.jsonl").write_text("\n".join(json.dumps(h) for h in HISTORY) + "\n")
    print("sample data written to", D)


if __name__ == "__main__":
    main()
