"""SQLite store: received webhooks (idempotency), events sent to Meta, the dead-letter queue, delivery log."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS received (
  event_id TEXT PRIMARY KEY, type TEXT, contact_id TEXT, received_at TEXT, payload TEXT, status TEXT, note TEXT
);
CREATE TABLE IF NOT EXISTS sent (
  capi_event_id TEXT, event_name TEXT, crm_event_id TEXT, sent_at TEXT, request TEXT, response TEXT,
  PRIMARY KEY (capi_event_id, event_name)
);
CREATE TABLE IF NOT EXISTS dead_letter (
  id INTEGER PRIMARY KEY AUTOINCREMENT, crm_event_id TEXT, payload TEXT, stage TEXT, error TEXT,
  attempts INTEGER DEFAULT 1, created_at TEXT, last_try_at TEXT, resolved_at TEXT
);
CREATE TABLE IF NOT EXISTS deliveries (
  id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, source TEXT, event_id TEXT, attempt INTEGER,
  request TEXT, response TEXT
);
"""


class Store:
    def __init__(self, path: Path | str = ":memory:"):
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def _q(self, sql, args=()):
        cur = self.db.execute(sql, args)
        self.db.commit()
        return cur

    # idempotency
    def seen(self, event_id: str) -> bool:
        return self._q("SELECT 1 FROM received WHERE event_id=?", (event_id,)).fetchone() is not None

    def record(self, event_id, type_, contact_id, at, payload, status, note=""):
        self._q("INSERT OR IGNORE INTO received VALUES (?,?,?,?,?,?,?)", (event_id, type_, contact_id, at, payload, status, note))

    def set_status(self, event_id, status, note=""):
        self._q("UPDATE received SET status=?, note=? WHERE event_id=?", (status, note, event_id))

    def already_sent(self, capi_event_id: str, event_name: str) -> bool:
        return self._q("SELECT 1 FROM sent WHERE capi_event_id=? AND event_name=?", (capi_event_id, event_name)).fetchone() is not None

    def mark_sent(self, ev: dict, crm_event_id: str, at: str, response: dict):
        self._q("INSERT OR IGNORE INTO sent VALUES (?,?,?,?,?,?)",
                (ev["event_id"], ev["event_name"], crm_event_id, at, json.dumps(ev), json.dumps(response)))

    # dead-letter queue
    def dead_letter(self, crm_event_id, payload, stage, error, at):
        self._q("INSERT INTO dead_letter(crm_event_id, payload, stage, error, created_at, last_try_at) VALUES (?,?,?,?,?,?)",
                (crm_event_id, payload, stage, error, at, at))

    def open_dead_letters(self) -> list[dict]:
        return [dict(r) for r in self._q("SELECT * FROM dead_letter WHERE resolved_at IS NULL ORDER BY id")]

    def all_dead_letters(self) -> list[dict]:
        return [dict(r) for r in self._q("SELECT * FROM dead_letter ORDER BY id")]

    def dl_retry(self, dl_id, error, at):
        self._q("UPDATE dead_letter SET attempts=attempts+1, error=?, last_try_at=? WHERE id=?", (error, at, dl_id))

    def dl_resolve(self, dl_id, at):
        self._q("UPDATE dead_letter SET attempts=attempts+1, resolved_at=?, last_try_at=? WHERE id=?", (at, at, dl_id))

    # delivery log (what the doctor reads)
    def log_delivery(self, at, source, event_id, attempt, request: dict, response: dict):
        self._q("INSERT INTO deliveries(at, source, event_id, attempt, request, response) VALUES (?,?,?,?,?,?)",
                (at, source, event_id, attempt, json.dumps(request), json.dumps(response)))

    def deliveries(self) -> list[dict]:
        rows = [dict(r) for r in self._q("SELECT * FROM deliveries ORDER BY id")]
        for r in rows:
            r["request"], r["response"] = json.loads(r["request"]), json.loads(r["response"])
        return rows

    def rows(self, table: str) -> list[dict]:
        assert table in ("received", "sent", "dead_letter")
        return [dict(r) for r in self._q(f"SELECT * FROM {table}")]
