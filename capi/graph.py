"""Meta Graph API adapter for the Conversions API:  POST /{api_version}/{pixel_id}/events

DRY_RUN=1 (the default) never calls the network: the exact request body is appended to out/outbox.jsonl
and a Graph-shaped success is returned. With DRY_RUN=0 and a real META_ACCESS_TOKEN it sends the request
with urllib. Live sending was not run for this repo.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

GRAPH_HOST = "https://graph.facebook.com"


class GraphError(Exception):
    def __init__(self, status: int, code: int | None, message: str, retry_after: int | None = None):
        super().__init__(f"HTTP {status} code {code}: {message}")
        self.status, self.code, self.message, self.retry_after = status, code, message, retry_after

    @property
    def retryable(self) -> bool:
        return self.status == 429 or self.status >= 500 or self.code in (1, 2, 4, 17, 32, 613, 80004)

    def to_dict(self) -> dict:
        return {"status": self.status, "error": {"code": self.code, "message": self.message, "type": "OAuthException" if self.code == 190 else "GraphMethodException"}}


def request_body(events: list[dict], token: str | None, test_event_code: str | None) -> dict:
    body = {"data": events}
    if test_event_code:
        body["test_event_code"] = test_event_code
    if token:
        body["access_token"] = token  # in the body, not the URL, so it does not end up in proxy logs
    return body


class GraphClient:
    def __init__(self, pixel_id: str, token: str | None = None, api_version: str | None = None,
                 test_event_code: str | None = None, dry_run: bool | None = None, outbox: Path | None = None):
        self.pixel_id = pixel_id
        self.token = token or os.environ.get("META_ACCESS_TOKEN")
        self.api_version = api_version or os.environ.get("GRAPH_API_VERSION", "v22.0")
        self.test_event_code = test_event_code if test_event_code is not None else os.environ.get("META_TEST_EVENT_CODE")
        self.dry_run = dry_run if dry_run is not None else os.environ.get("DRY_RUN", "1") != "0"
        self.outbox = outbox

    @property
    def url(self) -> str:
        return f"{GRAPH_HOST}/{self.api_version}/{self.pixel_id}/events"

    def send(self, events: list[dict]) -> dict:
        body = request_body(events, None if self.dry_run else self.token, self.test_event_code)
        if self.dry_run:
            if self.outbox:
                self.outbox.parent.mkdir(parents=True, exist_ok=True)
                with open(self.outbox, "a") as f:
                    f.write(json.dumps({"url": self.url, "body": body}) + "\n")
            return {"events_received": len(events), "messages": [], "fbtrace_id": "dry-run", "dry_run": True}
        if not self.token:
            raise GraphError(400, 190, "No access token set (META_ACCESS_TOKEN)")
        req = urllib.request.Request(self.url, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                err = json.loads(e.read()).get("error", {})
            except Exception:
                err = {}
            ra = e.headers.get("Retry-After")
            raise GraphError(e.code, err.get("code"), err.get("message", str(e)), int(ra) if ra and ra.isdigit() else None)


class ScriptedGraph(GraphClient):
    """Dry-run client that fails on cue, for the demo and tests: {event_id: [GraphError, ...]} pops one per call."""

    def __init__(self, *a, failures: dict[str, list[GraphError]] | None = None, **kw):
        super().__init__(*a, dry_run=True, **kw)
        self.failures = failures or {}

    def send(self, events: list[dict]) -> dict:
        for ev in events:
            queue = self.failures.get(ev["event_id"])
            if queue:
                raise queue.pop(0)
        return super().send(events)
