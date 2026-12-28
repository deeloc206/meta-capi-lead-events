"""Webhook processing: signature check -> idempotency -> CRM event to CAPI event -> validate -> send,
with failures parked in a dead-letter queue that can be replayed."""
from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone
from typing import Callable

from .events import Skip, build_event
from .graph import GraphClient, GraphError
from .store import Store

SIG_HEADER = "x-brightpath-signature"
TS_HEADER = "x-brightpath-timestamp"
MAX_SKEW_S = 300


def sign(secret: str, timestamp: str, raw: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), timestamp.encode() + b"." + raw, hashlib.sha256).hexdigest()


class Processor:
    def __init__(self, store: Store, graph: GraphClient, secret: str, now: Callable[[], datetime] | None = None):
        self.store, self.graph, self.secret = store, graph, secret
        self.now = now or (lambda: datetime.now(timezone.utc))

    def _iso(self) -> str:
        return self.now().strftime("%Y-%m-%dT%H:%M:%SZ")

    def handle(self, raw: bytes, headers: dict, attempt: int = 1) -> tuple[int, dict]:
        h = {k.lower(): v for k, v in headers.items()}
        status, body = self._handle(raw, h)
        event_id = body.get("event_id")
        self.store.log_delivery(self._iso(), "crm_webhook", event_id, attempt,
                                {"headers": {k: v for k, v in h.items() if k != SIG_HEADER}, "body": raw.decode("utf-8", "replace")[:2000]},
                                {"status": status, "body": body})
        return status, body

    def _handle(self, raw: bytes, h: dict) -> tuple[int, dict]:
        ctype = h.get("content-type", "")
        if not ctype.lower().startswith("application/json"):
            return 415, {"error": "unsupported_media_type", "detail": f"Content-Type must be application/json, got {ctype or 'none'!r}"}
        ts, sig = h.get(TS_HEADER, ""), h.get(SIG_HEADER, "")
        if not ts or not sig:
            return 401, {"error": "unsigned", "detail": "missing signature or timestamp header"}
        if not ts.isdigit() or abs(self.now().timestamp() - int(ts)) > MAX_SKEW_S:
            return 401, {"error": "stale_timestamp", "detail": "timestamp more than 5 minutes off; possible replay"}
        if not hmac.compare_digest(sign(self.secret, ts, raw), sig):
            return 401, {"error": "bad_signature", "detail": "HMAC does not match the body"}
        try:
            crm = json.loads(raw)
        except json.JSONDecodeError as e:
            return 400, {"error": "invalid_json", "detail": str(e)}
        missing = [k for k in ("event_id", "type", "timestamp") if not crm.get(k)]
        if not (crm.get("contact") or {}).get("id"):
            missing.append("contact.id")
        if missing:
            return 422, {"error": "missing_fields", "fields": missing, "event_id": crm.get("event_id")}
        eid = crm["event_id"]
        if self.store.seen(eid):
            return 200, {"status": "duplicate", "event_id": eid}
        self.store.record(eid, crm["type"], crm["contact"]["id"], self._iso(), raw.decode(), "processing")
        return self.process(crm)

    def process(self, crm: dict, dl_id: int | None = None) -> tuple[int, dict]:
        eid, at = crm["event_id"], self._iso()
        try:
            built = build_event(crm)
        except Skip as s:
            self.store.set_status(eid, "ignored", str(s))
            return 200, {"status": "ignored", "event_id": eid, "reason": str(s)}
        except (KeyError, TypeError, ValueError) as e:
            return self._park(crm, dl_id, "map", f"could not map event: {e!r}")
        ev = built["event"]
        from .validator import validate  # local import keeps module load order simple
        v = validate(ev, int(self.now().timestamp()))
        if not v["ok"]:
            return self._park(crm, dl_id, "validate", "; ".join(v["errors"]), extra={"capi_event": ev, "validation": v})
        if self.store.already_sent(ev["event_id"], ev["event_name"]):
            self.store.set_status(eid, "deduplicated", f"{ev['event_name']} {ev['event_id']} was already sent")
            if dl_id:
                self.store.dl_resolve(dl_id, at)
            return 200, {"status": "deduplicated", "event_id": eid, "capi_event_id": ev["event_id"]}
        try:
            resp = self.graph.send([ev])
            self.store.log_delivery(at, "capi", ev["event_id"], 1, {"url": self.graph.url, "event_name": ev["event_name"]}, {"status": 200, "body": resp})
        except GraphError as g:
            self.store.log_delivery(at, "capi", ev["event_id"], 1, {"url": self.graph.url, "event_name": ev["event_name"]}, g.to_dict())
            return self._park(crm, dl_id, "graph", str(g), extra={"capi_event": ev, "validation": v, "retryable": g.retryable})
        self.store.mark_sent(ev, eid, at, resp)
        self.store.set_status(eid, "sent", f"{ev['event_name']} match {v['match']['score']}/10")
        if dl_id:
            self.store.dl_resolve(dl_id, at)
        return 200, {"status": "sent", "event_id": eid, "capi_event": ev, "validation": v, "response": resp}

    def _park(self, crm: dict, dl_id: int | None, stage: str, error: str, extra: dict | None = None) -> tuple[int, dict]:
        """2xx on purpose: the CRM should not keep retrying something only a fix or a replay can solve."""
        at = self._iso()
        if dl_id:
            self.store.dl_retry(dl_id, error, at)
        else:
            self.store.dead_letter(crm["event_id"], json.dumps(crm), stage, error, at)
        self.store.set_status(crm["event_id"], "dead_lettered", f"{stage}: {error}")
        return 202, {"status": "dead_lettered", "event_id": crm["event_id"], "stage": stage, "error": error, **(extra or {})}

    def replay(self, only_id: int | None = None) -> list[dict]:
        out = []
        for dl in self.store.open_dead_letters():
            if only_id and dl["id"] != only_id:
                continue
            status, body = self.process(json.loads(dl["payload"]), dl_id=dl["id"])
            out.append({"dead_letter_id": dl["id"], "crm_event_id": dl["crm_event_id"], "result": body["status"],
                        "error": body.get("error")})
        return out
