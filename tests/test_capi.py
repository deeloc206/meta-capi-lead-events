import hashlib
import json
import threading
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import pytest

from capi import doctor
from capi.attribution import attribute, read_sessions
from capi.events import build_event, make_fbc
from capi.graph import GraphClient, GraphError, ScriptedGraph
from capi.hashing import norm_city, norm_country, norm_email, norm_name, norm_phone, norm_state, norm_zip, sha256
from capi.processor import Processor, sign
from capi.receiver import serve
from capi.store import Store
from capi.validator import score, validate

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
NOW = datetime(2026, 12, 30, 18, 0, tzinfo=timezone.utc)
SECRET = "test-secret"


def ev(name):
    return json.loads((DATA / "crm_events" / f"{name}.json").read_text())


def signed(payload, secret=SECRET, now=NOW):
    raw = json.dumps(payload).encode()
    ts = str(int(now.timestamp()))
    return raw, {"Content-Type": "application/json", "X-Brightpath-Timestamp": ts, "X-Brightpath-Signature": sign(secret, ts, raw)}


@pytest.fixture
def proc(tmp_path):
    return Processor(Store(), GraphClient("000111222333444", dry_run=True, outbox=tmp_path / "outbox.jsonl"), SECRET, now=lambda: NOW)


def test_hashing_normalization_vectors():
    assert norm_email(" John.Doe@Example.com ") == "john.doe@example.com"
    assert sha256(norm_email(" John.Doe@Example.com ")) == hashlib.sha256(b"john.doe@example.com").hexdigest()
    assert sha256("john.doe@example.com") == "836f82db99121b3481011f16b49dfa5fbc714a0d1b1b9f784a1ebbbf5b39577f"
    for raw, want in [("(619) 555-0101", "16195550101"), ("+1 858-555-0103", "18585550103"), ("619.555.0104", "16195550104"),
                      ("6195550107", "16195550107"), ("1-619-555-0101", "16195550101"), ("+44 20 7946 0958", "442079460958")]:
        assert norm_phone(raw) == want, raw
    assert norm_phone("020 7946 0958", "gb") == "442079460958"
    assert norm_phone("12") is None and norm_email("not-an-email") is None
    assert (norm_name(" José "), norm_name("Álvarez-Ortiz"), norm_city("San Diego"), norm_state("California"),
            norm_zip("92101-1234"), norm_country("United States")) == ("josé", "álvarezortiz", "sandiego", "ca", "92101", "us")


def test_capi_event_shape_and_fbc():
    e = build_event(ev("evt_1001_lead"))["event"]
    assert e["event_name"] == "Lead" and e["action_source"] == "website" and e["event_id"] == ev("evt_1001_lead")["attribution"]["pixel_event_id"]
    assert e["event_time"] == int(datetime(2026, 12, 27, 17, 0, 11, tzinfo=timezone.utc).timestamp())
    ud = e["user_data"]
    assert ud["em"] == [sha256("john.doe@example.com")] and ud["ph"] == [sha256("16195550101")]
    assert ud["client_ip_address"] == "203.0.113.10" and not ud["client_ip_address"].startswith("0") and len(ud["fbp"]) < 64  # not hashed
    assert ud["fbc"] == make_fbc("IwAR1demoJohnDoe", "2026-12-27T16:58:00Z") == f"fb.1.{int(datetime(2026, 12, 27, 16, 58, tzinfo=timezone.utc).timestamp()) * 1000}.IwAR1demoJohnDoe"
    p = build_event(ev("evt_1001_won"))["event"]
    assert p["event_name"] == "Purchase" and p["custom_data"]["value"] == 1800.0 and p["custom_data"]["currency"] == "USD"


def test_purchase_requires_value_and_currency():
    p = build_event(ev("evt_1003_won"))["event"]
    v = validate(p, int(NOW.timestamp()))
    assert not v["ok"] and "Purchase requires custom_data.currency" in v["errors"]
    p["custom_data"]["currency"] = "USD"
    p["custom_data"].pop("value")
    assert "Purchase requires custom_data.value" in validate(p, int(NOW.timestamp()))["errors"]
    p["custom_data"].update(value=2400.0, currency="US$")
    assert any("ISO 4217" in x for x in validate(p, int(NOW.timestamp()))["errors"])


def test_validator_catches_raw_pii_old_events_and_website_params():
    e = build_event(ev("evt_1001_lead"))["event"]
    now = int(NOW.timestamp())
    assert validate(e, now)["ok"]
    bad = json.loads(json.dumps(e))
    bad["user_data"]["em"] = ["john.doe@example.com"]
    assert any("not a SHA-256 hash" in x for x in validate(bad, now)["errors"])
    bad = json.loads(json.dumps(e))
    del bad["user_data"]["client_user_agent"]
    bad["event_time"] = now - 8 * 86400
    errs = validate(bad, now)["errors"]
    assert any("older than 7 days" in x for x in errs) and "website events need client_user_agent" in errs


def test_match_score_explains_missing_keys():
    weak = score({"fbp": "fb.1.1.2"})
    assert weak["grade"] == "Poor" and weak["missing"][0]["key"] == "email" and "add email" in weak["explanation"]
    full = score(build_event(ev("evt_1001_lead"))["event"]["user_data"])
    assert full["score"] == 10 and full["grade"] == "Great"
    phone_only = score(build_event(ev("evt_1005_lead"))["event"]["user_data"])
    assert 4 <= phone_only["score"] < 8 and phone_only["missing"][0]["key"] == "email"


def test_signature_rejects_tampered_payload(proc):
    raw, h = signed(ev("evt_1001_lead"))
    tampered = raw.replace(b"John.Doe@Example.com", b"attacker@example.com")
    assert proc.handle(tampered, h)[0] == 401
    h_old = dict(h, **{"X-Brightpath-Timestamp": str(int(NOW.timestamp()) - 3600)})
    assert proc.handle(raw, h_old)[1]["error"] == "stale_timestamp"
    assert proc.handle(raw, dict(h, **{"Content-Type": "text/plain"}))[0] == 415
    status, body = proc.handle(raw, h)
    assert status == 200 and body["status"] == "sent"


def test_missing_fields_rejected(proc):
    raw, h = signed(ev("evt_1011_lead"))
    status, body = proc.handle(raw, h)
    assert status == 422 and set(body["fields"]) == {"event_id", "contact.id"}


def test_event_id_dedupe(proc):
    raw, h = signed(ev("evt_1002_lead"))
    assert proc.handle(raw, h)[1]["status"] == "sent"
    assert proc.handle(raw, h, attempt=2)[1]["status"] == "duplicate"
    # a different CRM event that maps to the same Meta event (same pixel event id) is not sent twice either
    other = ev("evt_1002_lead")
    other["event_id"] = "evt_1002_lead_resent_by_second_workflow"
    raw2, h2 = signed(other)
    assert proc.handle(raw2, h2)[1]["status"] == "deduplicated"
    assert len(proc.store.rows("sent")) == 1


def test_replay_from_dead_letter(tmp_path):
    e = build_event(ev("evt_1004_appt"))["event"]
    graph = ScriptedGraph("000111222333444", outbox=tmp_path / "o.jsonl",
                          failures={e["event_id"]: [GraphError(429, 4, "Application request limit reached")]})
    p = Processor(Store(), graph, SECRET, now=lambda: NOW)
    for name in ("evt_1004_appt", "evt_1003_won"):
        raw, h = signed(ev(name))
        assert p.handle(raw, h)[1]["status"] == "dead_lettered"
    assert len(p.store.open_dead_letters()) == 2
    res = {r["crm_event_id"]: r["result"] for r in p.replay()}
    assert res == {"evt_1004_appt": "sent", "evt_1003_won": "dead_lettered"}  # invalid Purchase stays parked
    left = p.store.open_dead_letters()
    assert [d["crm_event_id"] for d in left] == ["evt_1003_won"] and left[0]["attempts"] == 2
    assert p.replay() and len(p.store.rows("sent")) == 1  # replaying again never double-sends
    lines = (tmp_path / "o.jsonl").read_text().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["body"]["data"][0]["event_name"] == "Schedule"


def test_graph_adapter_dry_run_request_shape(tmp_path):
    g = GraphClient("000111222333444", token="SECRET_TOKEN", api_version="v22.0", test_event_code="TEST1", dry_run=True, outbox=tmp_path / "o.jsonl")
    assert g.url == "https://graph.facebook.com/v22.0/000111222333444/events"
    r = g.send([build_event(ev("evt_1001_lead"))["event"]])
    assert r["events_received"] == 1 and r["dry_run"]
    line = json.loads((tmp_path / "o.jsonl").read_text())
    assert line["body"]["test_event_code"] == "TEST1" and "access_token" not in line["body"]
    assert GraphError(400, 190, "expired").retryable is False and GraphError(429, 4, "limit").retryable


def test_doctor_classifications():
    def d(source, status, body=None, error=None, headers=None, event_id="e1", attempt=1):
        resp = {"status": status, "body": body or {}}
        if error:
            resp["error"] = error
        return {"at": "2026-12-30T10:00:00Z", "source": source, "event_id": event_id, "attempt": attempt,
                "request": {"headers": headers or {"content-type": "application/json"}}, "response": resp}
    log = [
        d("crm_webhook", 415, {"error": "unsupported_media_type"}, headers={"content-type": "application/x-www-form-urlencoded"}),
        d("crm_webhook", 422, {"error": "missing_fields", "fields": ["contact.id"]}),
        d("crm_webhook", 200, {"status": "sent"}, event_id="e9"),
        d("crm_webhook", 200, {"status": "duplicate"}, event_id="e9", attempt=2),
        d("capi", 400, error={"code": 190, "message": "Error validating access token: Session has expired"}),
        d("capi", 429, error={"code": 4, "message": "Application request limit reached"}),
        d("crm_webhook", None, error={"message": "connection refused"}),
        d("sms", 400, error={"code": 30034, "message": "Message from an unregistered number"}),
        d("crm_webhook", 401, {"error": "bad_signature"}),
        d("crm_webhook", 202, {"status": "dead_lettered", "stage": "validate", "error": "Purchase requires custom_data.currency"}),
    ]
    cats = [x["category"] for x in doctor.diagnose(log)]
    assert cats == ["wrong_content_type", "missing_fields", "ok", "retry_duplicate", "expired_token", "rate_limited",
                    "receiver_down", "sms_unregistered", "bad_signature", "purchase_params"]
    assert all(x["fix"] for x in doctor.diagnose(log) if x["category"] != "ok")


def test_http_receiver_end_to_end(tmp_path):
    p = Processor(Store(tmp_path / "t.db"), GraphClient("000111222333444", dry_run=True), SECRET, now=lambda: NOW)
    srv = serve(p, "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        raw, h = signed(ev("evt_1001_won"))
        req = urllib.request.Request(f"http://127.0.0.1:{srv.server_port}/webhooks/crm", data=raw, headers=h, method="POST")
        with urllib.request.urlopen(req, timeout=5) as r:
            body = json.loads(r.read())
        assert r.status == 200 and body["status"] == "sent" and body["capi_event"]["event_name"] == "Purchase"
        with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_port}/health", timeout=5) as r:
            assert json.loads(r.read())["ok"]
    finally:
        srv.shutdown()


def test_attribution_first_vs_last_touch():
    events = [ev(n) for n in ("evt_1001_lead", "evt_1001_appt", "evt_1001_won", "evt_1003_lead", "evt_1003_won")]
    a = attribute(read_sessions(DATA / "sessions.csv"), events)
    c3 = next(c for c in a["contacts"] if c["contact_id"] == "c_1003")
    assert (c3["first_touch"], c3["last_touch"], c3["won_value"]) == ("Meta ads", "Google ads", 2400.0)
    c1 = next(c for c in a["contacts"] if c["contact_id"] == "c_1001")
    assert (c1["first_touch"], c1["last_touch"]) == ("Google organic", "Meta ads") and c1["fbc"].endswith(".IwAR1demoJohnDoe")
    assert {r["channel"]: r["revenue"] for r in a["last_touch"]} == {"Meta ads": 1800.0, "Google ads": 2400.0}


def test_full_demo(tmp_path):
    from capi.demo import run
    r = run(out=tmp_path / "out", site=None)
    results = [d["result"] for d in r["deliveries"]]
    assert results.count("sent") == 8 and "duplicate" in results and "bad_signature" in results
    assert {"unsupported_media_type", "missing_fields", "ignored"} <= set(results)
    assert len(r["dead_letter_before_replay"]) == 4 and len(r["dead_letter_after_replay"]) == 2
    assert r["sent_count"] == 10
    assert {"expired_token", "rate_limited", "wrong_content_type", "sms_unregistered"} <= set(r["doctor_summary"])


def test_n8n_template_structure():
    wf = json.loads((ROOT / "n8n" / "capi-feedback.json").read_text())
    names = {n["name"] for n in wf["nodes"]}
    types = [n["type"] for n in wf["nodes"]]
    assert {"n8n-nodes-base.webhook", "n8n-nodes-base.code", "n8n-nodes-base.httpRequest", "n8n-nodes-base.if", "n8n-nodes-base.slack"} <= set(types)
    for src, c in wf["connections"].items():
        assert src in names and all(e["node"] in names for outs in c["main"] for e in outs)
    http = next(n for n in wf["nodes"] if n["type"] == "n8n-nodes-base.httpRequest")
    assert "/events" in http["parameters"]["url"]
