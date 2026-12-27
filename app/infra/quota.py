"""Per-customer quota management (free, standard, pro tiers)."""

from __future__ import annotations

import datetime as dt
import threading
import time
from typing import Any

TIER_LIMITS: dict[str, int] = {
    "free": 100,
    "standard": 1000,
    "pro": 10000,
}


class QuotaManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tiers: dict[str, str] = {}
        self._usage: dict[str, dict[str, Any]] = {}

    def _today_key(self) -> tuple[str, int]:
        now = dt.datetime.now(dt.timezone.utc)
        tomorrow = (now + dt.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        return now.strftime("%Y-%m-%d"), int(tomorrow.timestamp())

    def set_tier(self, customer_id: str, tier: str) -> dict[str, Any]:
        normalized = tier.strip().lower()
        if normalized not in TIER_LIMITS:
            raise ValueError(f"Invalid tier '{tier}'. Allowed: {sorted(TIER_LIMITS)}")
        with self._lock:
            self._tiers[customer_id] = normalized
        return self.get_status(customer_id)

    def get_status(self, customer_id: str) -> dict[str, Any]:
        day, reset_ts = self._today_key()
        with self._lock:
            tier = self._tiers.get(customer_id, "free")
            limit = TIER_LIMITS[tier]
            entry = self._usage.get(customer_id)
            used = entry["used"] if entry and entry["day"] == day else 0
            return {
                "customer_id": customer_id,
                "tier": tier,
                "limit": limit,
                "used": used,
                "remaining": max(0, limit - used),
                "reset_at": reset_ts,
                "day": day,
            }

    def consume(self, customer_id: str, cost: int = 1) -> tuple[bool, dict[str, Any]]:
        day, reset_ts = self._today_key()
        with self._lock:
            tier = self._tiers.get(customer_id, "free")
            limit = TIER_LIMITS[tier]
            entry = self._usage.get(customer_id)
            if not entry or entry["day"] != day:
                entry = {"day": day, "used": 0, "updated_at": time.time()}
                self._usage[customer_id] = entry
            if entry["used"] + cost > limit:
                return False, {
                    "customer_id": customer_id,
                    "tier": tier,
                    "limit": limit,
                    "used": entry["used"],
                    "remaining": 0,
                    "reset_at": reset_ts,
                    "day": day,
                }
            entry["used"] += cost
            entry["updated_at"] = time.time()
            return True, {
                "customer_id": customer_id,
                "tier": tier,
                "limit": limit,
                "used": entry["used"],
                "remaining": max(0, limit - entry["used"]),
                "reset_at": reset_ts,
                "day": day,
            }

    def list_all(self) -> list[dict[str, Any]]:
        with self._lock:
            ids = sorted(set(self._tiers.keys()) | set(self._usage.keys()))
        return [self.get_status(cid) for cid in ids]


quota_manager = QuotaManager()
