"""Structured append-only audit trail for security and compliance."""

from __future__ import annotations

import collections
import datetime as dt
import json
import os
import threading
from pathlib import Path
from typing import Any, Optional

AUDIT_LOG_PATH = Path(__file__).resolve().parents[2] / "audit_log.jsonl"
_MAX_IN_MEMORY = 500
_lock = threading.Lock()
_events: collections.deque[dict[str, Any]] = collections.deque(maxlen=_MAX_IN_MEMORY)


def record_audit_event(
    action: str,
    resource: str,
    ip: str = "internal",
    actor: str = "anonymous",
    role: str = "system",
    status_code: int = 200,
    latency_ms: float = 0.0,
    request_id: Optional[str] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    event = {
        "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
        "actor": actor,
        "role": role,
        "action": action,
        "resource": resource,
        "ip": ip,
        "status_code": status_code,
        "latency_ms": latency_ms,
        "request_id": request_id,
        "metadata": metadata or {},
    }
    with _lock:
        _events.appendleft(event)
        try:
            os.makedirs(AUDIT_LOG_PATH.parent, exist_ok=True)
            with AUDIT_LOG_PATH.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        except OSError:
            pass
    return event


def list_audit_events(limit: int = 100, action_filter: Optional[str] = None) -> list[dict[str, Any]]:
    with _lock:
        items = list(_events)
    if action_filter:
        needle = action_filter.lower()
        items = [e for e in items if needle in e["action"].lower() or needle in e["resource"].lower()]
    return items[: max(1, min(limit, _MAX_IN_MEMORY))]
