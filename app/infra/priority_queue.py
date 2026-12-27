"""Priority queue ensuring payments run before alerts, listings, and analytics."""

from __future__ import annotations

import datetime as dt
import heapq
import itertools
import threading
import uuid
from typing import Any, Optional

PRIORITY_LEVELS: dict[str, int] = {
    "payment": 1,     # CRITICAL: payments / settlements first
    "critical": 1,
    "alert": 2,       # HIGH: invasive outbreaks / safety blocks
    "high": 2,
    "listing": 3,     # NORMAL: residue listings / buyer offers
    "normal": 3,
    "analytics": 4,   # LOW: reports / CSV exports / emails
    "low": 4,
}


class PriorityJobQueue:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._heap: list[tuple[int, int, dict[str, Any]]] = []
        self._processed: list[dict[str, Any]] = []
        self._seq = itertools.count()

    def enqueue(
        self,
        job_type: str,
        payload: dict[str, Any],
        priority: Optional[str] = None,
    ) -> dict[str, Any]:
        key = (priority or job_type).strip().lower()
        rank = PRIORITY_LEVELS.get(key, 3)
        job = {
            "id": str(uuid.uuid4())[:8],
            "job_type": job_type,
            "priority_label": key if key in PRIORITY_LEVELS else "normal",
            "priority_rank": rank,
            "payload": payload,
            "status": "queued",
            "enqueued_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "processed_at": None,
        }
        with self._lock:
            heapq.heappush(self._heap, (rank, next(self._seq), job))
        return job

    def process_next(self) -> Optional[dict[str, Any]]:
        with self._lock:
            if not self._heap:
                return None
            _rank, _seq, job = heapq.heappop(self._heap)
            job["status"] = "completed"
            job["processed_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
            self._processed.insert(0, job)
            self._processed = self._processed[:50]
            return job

    def process_all(self, limit: int = 20) -> list[dict[str, Any]]:
        done: list[dict[str, Any]] = []
        for _ in range(limit):
            job = self.process_next()
            if not job:
                break
            done.append(job)
        return done

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            queued = [item[2] for item in sorted(self._heap, key=lambda x: (x[0], x[1]))]
            return {
                "queued_count": len(queued),
                "queued": queued,
                "recent_completed": list(self._processed[:20]),
                "priority_order": ["1: payment/critical", "2: alert/high", "3: listing/normal", "4: analytics/low"],
            }


priority_queue = PriorityJobQueue()
