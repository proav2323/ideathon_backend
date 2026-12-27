"""Lightweight Service Discovery registry and Multi-Region Failover circuit breaker."""

from __future__ import annotations

import time
from typing import Any, Optional

from app.config import get_settings


class ServiceRegistry:
    """In-memory service discovery with heartbeat TTL."""

    def __init__(self) -> None:
        self._services: dict[str, dict[str, Any]] = {}
        self._seed_defaults()

    def _seed_defaults(self) -> None:
        settings = get_settings()
        now = time.time()
        self._services["cropcycle-api"] = {
            "name": "cropcycle-api",
            "url": "https://ideathon-backend-7gbf.onrender.com",
            "region": settings.primary_region,
            "version": settings.app_version,
            "ttl_seconds": 120,
            "last_heartbeat": now,
            "pinned": True,
        }

    def register(
        self,
        name: str,
        url: str,
        region: str = "ap-south-1",
        version: str = "1.0.0",
        ttl_seconds: int = 60,
    ) -> dict[str, Any]:
        record = {
            "name": name,
            "url": url,
            "region": region,
            "version": version,
            "ttl_seconds": max(15, min(ttl_seconds, 3600)),
            "last_heartbeat": time.time(),
            "pinned": False,
        }
        self._services[name] = record
        return {**record, "status": "healthy"}

    def heartbeat(self, name: str) -> Optional[dict[str, Any]]:
        record = self._services.get(name)
        if not record:
            return None
        record["last_heartbeat"] = time.time()
        return {**record, "status": "healthy"}

    def list_services(self) -> list[dict[str, Any]]:
        now = time.time()
        out: list[dict[str, Any]] = []
        for record in self._services.values():
            age = now - record["last_heartbeat"]
            healthy = record.get("pinned", False) or age <= record["ttl_seconds"]
            out.append({
                "name": record["name"],
                "url": record["url"],
                "region": record["region"],
                "version": record["version"],
                "status": "healthy" if healthy else "stale",
                "seconds_since_heartbeat": round(age, 1),
            })
        return out


class RegionFailoverManager:
    """Multi-region circuit breaker selecting the healthiest region."""

    def __init__(self) -> None:
        settings = get_settings()
        self.regions: list[str] = [settings.primary_region, *settings.secondary_regions]
        self._failures: dict[str, int] = {r: 0 for r in self.regions}
        self._open_until: dict[str, float] = {}
        self._threshold = 3
        self._cooldown_seconds = 30

    def record_failure(self, region: str) -> None:
        self._failures[region] = self._failures.get(region, 0) + 1
        if self._failures[region] >= self._threshold:
            self._open_until[region] = time.time() + self._cooldown_seconds

    def record_success(self, region: str) -> None:
        self._failures[region] = 0
        self._open_until.pop(region, None)

    def select_active_region(self) -> str:
        now = time.time()
        for region in self.regions:
            if self._open_until.get(region, 0) <= now:
                return region
        # All open -> half-open fallback to primary
        return self.regions[0]

    def status(self) -> dict[str, Any]:
        now = time.time()
        active = self.select_active_region()
        details = []
        for r in self.regions:
            open_until = self._open_until.get(r, 0)
            state = "open" if open_until > now else "closed"
            details.append({
                "region": r,
                "circuit_state": state,
                "failures": self._failures.get(r, 0),
                "retry_in_seconds": max(0, int(open_until - now)),
                "is_active": r == active,
            })
        return {"active_region": active, "regions": details}


service_registry = ServiceRegistry()
region_failover = RegionFailoverManager()
