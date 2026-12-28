"""End-to-end demo, fully offline:  python3 -m capi.demo

Starts the real HTTP webhook receiver on a local port, sends the sample CRM webhooks to it over HTTP
(signed, plus a retry, a tampered body, a wrong content type and a payload with missing fields),
lets two Meta calls fail on cue (rate limit, expired token), replays the dead-letter queue, runs the
webhook doctor and the attribution report, and writes out/ and site/data.js.
Meta calls run in DRY_RUN: request bodies go to out/outbox.jsonl, nothing leaves the machine.
"""
from __future__ import annotations

import json
import shutil
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from . import doctor
from .attribution import attribute, read_sessions
from .events import Skip, build_event
from .graph import GraphError, ScriptedGraph
from .processor import Processor, sign
from .receiver import serve
from .store import Store
from .validator import validate

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT, SITE = ROOT / "data", ROOT / "out", ROOT / "site"


def post(url: str, raw: bytes, headers: dict) -> tuple[int, dict]:
    req = urllib.request.Request(url, data=raw, method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def run(data: Path = DATA, out: Path = OUT, site: Path | None = SITE) -> dict:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    cfg = json.loads((data / "config.json").read_text())
    now = datetime.fromisoformat(cfg["now"].replace("Z", "+00:00"))
    failures = {k: [GraphError(f["status"], f["code"], f["message"]) for f in v]
                for k, v in json.loads((data / "graph_failures.json").read_text()).items()}
    store = Store(out / "capi.db")
    graph = ScriptedGraph(cfg["pixel_id"], test_event_code=cfg["test_event_code"], outbox=out / "outbox.jsonl", failures=failures)
    from datetime import timedelta
    clock = {"t": now}  # simulated clock: each delivery 30 s after the previous one
    proc = Processor(store, graph, cfg["webhook_secret"], now=lambda: clock["t"])

    srv = serve(proc, "127.0.0.1", 0)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    url = f"http://127.0.0.1:{srv.server_port}/webhooks/crm"
    events = {p.stem: json.loads(p.read_text()) for p in sorted((data / "crm_events").glob("*.json"))}

    sent_log = []
    try:
        for d in json.loads((data / "deliveries.json").read_text()):
            payload = events[d["event"]]
            raw = json.dumps(payload, ensure_ascii=False).encode()
            clock["t"] += timedelta(seconds=30)
            ts = str(int(clock["t"].timestamp()))
            headers = {"Content-Type": "application/json", "X-Brightpath-Timestamp": ts,
                       "X-Brightpath-Signature": sign(cfg["webhook_secret"], ts, raw), "X-Delivery-Attempt": str(d.get("attempt", 1))}
            if d.get("tamper"):
                raw = raw.replace(b"pat.gray@example.com", b"attacker@example.com")
            if d.get("content_type"):
                headers["Content-Type"] = d["content_type"]
                raw = urllib.parse.urlencode({"payload": raw.decode()}).encode()
            status, body = post(url, raw, headers)
            sent_log.append({"event": d["event"], "attempt": d.get("attempt", 1), "note": d.get("note"), "http_status": status,
                             "result": body.get("status") or body.get("error"), "detail": body.get("error") if body.get("status") else body.get("detail") or body.get("fields")})
        open_before = store.open_dead_letters()
        clock["t"] += timedelta(minutes=20)
        replay = proc.replay()  # the rate-limit window has passed and the token was refreshed (scripted failures used up)
    finally:
        srv.shutdown()

    # event inspector: every sample event, raw -> normalized -> hashed CAPI payload -> validation
    inspector = []
    for eid, crm in events.items():
        item = {"id": eid, "type": crm.get("type"), "raw": crm}
        try:
            b = build_event(crm)
            item.update(normalized=b["normalized"], capi={"data": [b["event"]], "test_event_code": cfg["test_event_code"]},
                        validation=validate(b["event"], int(clock["t"].timestamp())))
        except Skip as s:
            item.update(skipped=str(s))
        except (KeyError, TypeError) as e:
            item.update(error=f"cannot map: missing {e}")
        rec = next((r for r in store.rows("received") if r["event_id"] == eid), None)
        item["outcome"] = {"status": rec["status"], "note": rec["note"]} if rec else \
            next(({"status": s["result"], "note": str(s["detail"])} for s in sent_log if s["event"] == eid), None)
        inspector.append(item)

    history = doctor.load_history(data / "crm_webhook_history.jsonl")
    deliveries = sorted(history + [{k: v for k, v in d.items() if k != "id"} for d in store.deliveries()], key=lambda x: x["at"])
    diags = doctor.diagnose(deliveries)
    accepted = {r["event_id"] for r in store.rows("received")}
    attrib = attribute(read_sessions(data / "sessions.csv"), [e for e in events.values() if e.get("event_id") in accepted])

    result = {
        "now": cfg["now"], "agency": cfg["agency"], "client": cfg["client"], "pixel_id": cfg["pixel_id"],
        "graph_url": graph.url, "dry_run": True,
        "deliveries": sent_log, "dead_letter_before_replay": open_before, "replay": replay,
        "dead_letter_after_replay": store.open_dead_letters(),
        "received": store.rows("received"), "sent_count": len(store.rows("sent")),
        "inspector": inspector, "doctor": diags, "doctor_summary": doctor.summary(diags), "slack_alert": doctor.slack_text(diags),
        "attribution": attrib,
    }
    (out / "run.json").write_text(json.dumps(result, indent=2, ensure_ascii=False, default=str))
    (out / "dead_letter.json").write_text(json.dumps(store.all_dead_letters(), indent=2, ensure_ascii=False))
    lines = ["# Webhook doctor report", "", f"{len(diags)} deliveries read; problems: " +
             ", ".join(f"{k} {v}" for k, v in result["doctor_summary"].items()), ""]
    for d in diags:
        if d["category"] in ("ok", "ignored"):
            continue
        lines += [f"## {d['at']} · {d['source']} · {d['event_id'] or '-'} · {d['title']}", f"Severity: {d['severity']}", "", d["fix"], ""]
    (out / "doctor_report.md").write_text("\n".join(lines))
    with open(out / "attribution.csv", "w") as f:
        f.write("model,channel,leads,booked,won,revenue\n")
        for model in ("first_touch", "last_touch"):
            for r in attrib[model]:
                f.write(f"{model},{r['channel']},{r['leads']},{r['booked']},{r['won']},{r['revenue']:.2f}\n")
    if site is not None:
        site.mkdir(exist_ok=True)
        (site / "data.js").write_text("window.RUN = " + json.dumps(result, ensure_ascii=False, default=str) + ";\n")
    return result


def main():
    r = run()
    by = {}
    for d in r["deliveries"]:
        by[d["result"]] = by.get(d["result"], 0) + 1
    print(f"Webhooks delivered over HTTP: {len(r['deliveries'])}  " + ", ".join(f"{k}: {v}" for k, v in by.items()))
    print(f"Dead-letter queue: {len(r['dead_letter_before_replay'])} before replay, {len(r['dead_letter_after_replay'])} after "
          f"({sum(x['result'] == 'sent' for x in r['replay'])} replayed and sent)")
    print(f"Events in the Meta outbox (DRY_RUN): {r['sent_count']}")
    print("Doctor: " + ", ".join(f"{k} {v}" for k, v in r["doctor_summary"].items()))
    print("Wrote out/ (run.json, capi.db, outbox.jsonl, dead_letter.json, doctor_report.md, attribution.csv) and site/data.js")


if __name__ == "__main__":
    main()
