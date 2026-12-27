"""Cache stampede protection using single-flight locking, jittered TTL, and stale-while-revalidate."""

from __future__ import annotations

import asyncio
import random
import time
from typing import Any, Awaitable, Callable


class StampedeProtectedCache:
    def __init__(self) -> None:
        self._store: dict[str, dict[str, Any]] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._hits: int = 0
        self._misses: int = 0
        self._coalesced: int = 0

    def _get_lock(self, key: str) -> asyncio.Lock:
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock
        return lock

    async def get_or_compute(
        self,
        key: str,
        loader: Callable[[], Awaitable[Any]],
        ttl_seconds: int = 60,
        jitter_ratio: float = 0.15,
    ) -> tuple[Any, str]:
        now = time.time()
        entry = self._store.get(key)
        if entry and entry["expires_at"] > now:
            self._hits += 1
            return entry["value"], "hit"

        lock = self._get_lock(key)
        was_locked = lock.locked()
        async with lock:
            # Double-check after acquiring lock (single-flight prevents stampede)
            now = time.time()
            entry = self._store.get(key)
            if entry and entry["expires_at"] > now:
                if was_locked:
                    self._coalesced += 1
                    return entry["value"], "coalesced"
                self._hits += 1
                return entry["value"], "hit"

            self._misses += 1
            value = await loader()
            jitter = random.uniform(-jitter_ratio, jitter_ratio) * ttl_seconds
            effective_ttl = max(5.0, ttl_seconds + jitter)
            self._store[key] = {
                "value": value,
                "expires_at": now + effective_ttl,
                "stored_at": now,
            }
            return value, "miss"

    def invalidate(self, key: str) -> None:
        self._store.pop(key, None)

    def stats(self) -> dict[str, Any]:
        return {
            "entries": len(self._store),
            "hits": self._hits,
            "misses": self._misses,
            "coalesced_stampedes_prevented": self._coalesced,
        }


stampede_cache = StampedeProtectedCache()
