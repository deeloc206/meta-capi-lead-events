"""Replay the dead-letter queue:  python3 -m capi.replay [--id N] [--db out/capi.db]

Each open item is rebuilt from its stored CRM payload, validated again and sent (DRY_RUN by default).
Items that still fail stay in the queue with the new error and attempt count; nothing is sent twice
because every send is checked against the `sent` table by Meta event_id + event_name.
"""
from __future__ import annotations

import argparse
import os
from datetime import datetime
from pathlib import Path

from .graph import GraphClient
from .processor import Processor
from .store import Store

ROOT = Path(__file__).resolve().parents[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", type=int)
    ap.add_argument("--db", default=str(ROOT / "out" / "capi.db"))
    ap.add_argument("--now", help="ISO time to validate against (the demo data uses 2026-12-30T18:20:00Z); default: real time")
    a = ap.parse_args()
    store = Store(a.db)
    graph = GraphClient(os.environ.get("PIXEL_ID", "000111222333444"), outbox=Path(a.db).parent / "outbox.jsonl")
    now = (lambda: datetime.fromisoformat(a.now.replace("Z", "+00:00"))) if a.now else None
    res = Processor(store, graph, os.environ.get("WEBHOOK_SECRET", "unused-for-replay"), now=now).replay(a.id)
    for r in res:
        print(f"#{r['dead_letter_id']} {r['crm_event_id']}: {r['result']}" + (f" ({r['error']})" if r["error"] else ""))
    print(f"{sum(r['result'] == 'sent' for r in res)} sent, {len(store.open_dead_letters())} still open")


if __name__ == "__main__":
    main()
