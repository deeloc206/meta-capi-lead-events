"""HTTP webhook receiver (standard library http.server).

  python3 -m capi.receiver            # listens on :8787, POST /webhooks/crm, GET /health
Env: WEBHOOK_SECRET, PIXEL_ID, META_ACCESS_TOKEN, META_TEST_EVENT_CODE, DRY_RUN (default 1), CAPI_DB (default out/capi.db)
"""
from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .graph import GraphClient
from .processor import Processor
from .store import Store

ROOT = Path(__file__).resolve().parents[1]


def make_handler(proc: Processor):
    lock = threading.Lock()  # one webhook at a time: SQLite + simple idempotency

    class Handler(BaseHTTPRequestHandler):
        server_version = "BrightpathCAPI/1.0"

        def log_message(self, *a):  # quiet
            pass

        def _send(self, status: int, body: dict):
            data = json.dumps(body, default=str).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/health":
                return self._send(200, {"ok": True, "dead_letters_open": len(proc.store.open_dead_letters())})
            self._send(404, {"error": "not_found"})

        def do_POST(self):
            if self.path != "/webhooks/crm":
                return self._send(404, {"error": "not_found"})
            n = int(self.headers.get("Content-Length") or 0)
            if n > 1_000_000:
                return self._send(413, {"error": "too_large"})
            raw = self.rfile.read(n)
            attempt = int(self.headers.get("X-Delivery-Attempt") or 1)
            with lock:
                status, body = proc.handle(raw, dict(self.headers.items()), attempt)
            self._send(status, body)

    return Handler


def serve(proc: Processor, host: str = "127.0.0.1", port: int = 8787) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(proc))


def main():
    secret = os.environ.get("WEBHOOK_SECRET")
    if not secret:
        raise SystemExit("set WEBHOOK_SECRET")
    db = Path(os.environ.get("CAPI_DB", ROOT / "out" / "capi.db"))
    db.parent.mkdir(parents=True, exist_ok=True)
    graph = GraphClient(os.environ.get("PIXEL_ID", "000111222333444"), outbox=db.parent / "outbox.jsonl")
    srv = serve(Processor(Store(db), graph, secret), "0.0.0.0", int(os.environ.get("PORT", 8787)))
    print(f"listening on :{srv.server_port}  dry_run={graph.dry_run}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
