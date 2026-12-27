"""WAF Firewall, DDoS sliding-window rate limiting, and mTLS proxy verification."""

from __future__ import annotations

import collections
import re
import time
import uuid
from typing import Callable, Optional

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import get_settings
from app.security.audit import record_audit_event

# --- WAF Signatures (SQLi, XSS, path traversal, scanner agents) ---
SUSPICIOUS_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(\.\./|\.\.\\|%2e%2e%2f|%2e%2e\\)", re.IGNORECASE),
    re.compile(r"(<script\b|javascript:|onerror\s*=|onload\s*=)", re.IGNORECASE),
    re.compile(r"\b(union\s+select|drop\s+table|insert\s+into|delete\s+from|or\s+1\s*=\s*1)\b", re.IGNORECASE),
    re.compile(r"(;\s*(cat|ls|whoami|wget|curl|nc|bash|sh)\b)", re.IGNORECASE),
)

BLOCKED_USER_AGENTS: tuple[str, ...] = (
    "sqlmap",
    "nikto",
    "masscan",
    "acunetix",
    "nessus",
)

ALLOWED_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"}


class SecurityState:
    """In-memory firewall & DDoS state (swap with Redis for multi-instance deployments)."""

    def __init__(self) -> None:
        self.ip_requests: dict[str, collections.deque[float]] = collections.defaultdict(collections.deque)
        self.banned_ips: dict[str, float] = {}
        self.manual_denylist: set[str] = set()
        self.manual_allowlist: set[str] = set()
        self.blocked_count: int = 0
        self.rate_limited_count: int = 0
        self.waf_blocked_count: int = 0
        self.mtls_rejected_count: int = 0

    def is_banned(self, ip: str) -> tuple[bool, int]:
        if ip in self.manual_allowlist:
            return False, 0
        if ip in self.manual_denylist:
            return True, 3600
        until = self.banned_ips.get(ip)
        if not until:
            return False, 0
        remaining = int(until - time.time())
        if remaining <= 0:
            self.banned_ips.pop(ip, None)
            return False, 0
        return True, remaining

    def ban_ip(self, ip: str, seconds: int = 300) -> None:
        if ip in self.manual_allowlist:
            return
        self.banned_ips[ip] = time.time() + seconds

    def unban_ip(self, ip: str) -> None:
        self.banned_ips.pop(ip, None)
        self.manual_denylist.discard(ip)

    def check_rate_limit(self, ip: str, max_requests: int, window_seconds: int) -> tuple[bool, int, int]:
        now = time.time()
        bucket = self.ip_requests[ip]
        cutoff = now - window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= max_requests:
            retry_after = max(1, int(window_seconds - (now - bucket[0])))
            return False, 0, retry_after
        bucket.append(now)
        remaining = max(0, max_requests - len(bucket))
        return True, remaining, 0

    def stats(self) -> dict[str, object]:
        now = time.time()
        active_bans = {ip: max(0, int(until - now)) for ip, until in self.banned_ips.items() if until > now}
        return {
            "waf_blocked_count": self.waf_blocked_count,
            "rate_limited_count": self.rate_limited_count,
            "mtls_rejected_count": self.mtls_rejected_count,
            "total_blocked": self.blocked_count,
            "active_temp_bans": active_bans,
            "manual_denylist": sorted(self.manual_denylist),
            "manual_allowlist": sorted(self.manual_allowlist),
        }


security_state = SecurityState()


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def verify_mtls_headers(request: Request, allowed_cns: Optional[set[str]] = None) -> tuple[bool, str]:
    """Validate reverse-proxy-terminated mTLS client certificate headers."""
    verify_status = (request.headers.get("x-ssl-client-verify") or "").strip().upper()
    client_dn = (request.headers.get("x-ssl-client-dn") or "").strip()
    client_fp = (request.headers.get("x-client-cert-fingerprint") or "").strip()

    if verify_status != "SUCCESS":
        return False, "Missing or unverified mTLS client certificate"

    if allowed_cns:
        matched = any(f"CN={cn}" in client_dn or cn == client_dn for cn in allowed_cns)
        if not matched:
            return False, "Client certificate CN is not allowlisted"

    if not client_dn and not client_fp:
        return False, "Client certificate identity missing"

    return True, client_dn or client_fp


def _inspect_payload(text: str) -> Optional[str]:
    for pattern in SUSPICIOUS_PATTERNS:
        if pattern.search(text):
            return pattern.pattern
    return None


class FirewallAndDDoSMiddleware(BaseHTTPMiddleware):
    """Combined WAF firewall, DDoS rate limiter, mTLS guard, and security headers."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        settings = get_settings()
        start = time.perf_counter()
        request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        request.state.request_id = request_id
        ip = get_client_ip(request)
        path = request.url.path

        # 1. Method allowlist
        if request.method not in ALLOWED_METHODS:
            security_state.blocked_count += 1
            return JSONResponse(status_code=405, content={"detail": "Method not allowed."})

        # 2. Check temp ban / denylist
        banned, retry_after = security_state.is_banned(ip)
        if banned:
            security_state.blocked_count += 1
            return JSONResponse(
                status_code=403,
                content={"detail": "Request blocked by firewall."},
                headers={"Retry-After": str(retry_after), "X-Request-ID": request_id},
            )

        # 3. Payload size check (protect against oversized floods)
        max_bytes = max(1, settings.max_upload_mb) * 1024 * 1024
        content_length = request.headers.get("content-length")
        if content_length and content_length.isdigit() and int(content_length) > max_bytes:
            security_state.waf_blocked_count += 1
            security_state.blocked_count += 1
            return JSONResponse(
                status_code=413,
                content={"detail": f"Request payload exceeds {settings.max_upload_mb}MB limit."},
                headers={"X-Request-ID": request_id},
            )

        # 4. DDoS / Sliding-window rate limiting
        # Skip rate limiting for lightweight health probes and SSE heartbeats
        rate_remaining = settings.rate_limit_max_requests
        if path not in {"/health", "/"}:
            allowed, rate_remaining, retry_after = security_state.check_rate_limit(
                ip=ip,
                max_requests=settings.rate_limit_max_requests,
                window_seconds=settings.rate_limit_window_seconds,
            )
            if not allowed:
                security_state.rate_limited_count += 1
                security_state.blocked_count += 1
                # Auto-ban abusive burst IPs (more than 2x burst threshold)
                if len(security_state.ip_requests[ip]) >= settings.rate_limit_max_requests * 2:
                    security_state.ban_ip(ip, seconds=settings.ddos_ban_seconds)
                record_audit_event(
                    action="rate_limit_exceeded",
                    resource=path,
                    ip=ip,
                    status_code=429,
                    request_id=request_id,
                )
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Too many requests. Please slow down and try again."},
                    headers={
                        "Retry-After": str(retry_after),
                        "X-RateLimit-Limit": str(settings.rate_limit_max_requests),
                        "X-RateLimit-Remaining": "0",
                        "X-Request-ID": request_id,
                    },
                )

        # 5. WAF inspection (User-Agent, path, query string)
        ua = (request.headers.get("user-agent") or "").lower()
        if any(bad in ua for bad in BLOCKED_USER_AGENTS):
            security_state.waf_blocked_count += 1
            security_state.blocked_count += 1
            record_audit_event(action="waf_blocked_ua", resource=path, ip=ip, status_code=403, request_id=request_id)
            return JSONResponse(status_code=403, content={"detail": "Request blocked by firewall."})

        suspect = _inspect_payload(f"{path}?{request.url.query}")
        if suspect:
            security_state.waf_blocked_count += 1
            security_state.blocked_count += 1
            record_audit_event(
                action="waf_blocked_pattern",
                resource=path,
                ip=ip,
                status_code=403,
                request_id=request_id,
                metadata={"pattern": suspect},
            )
            return JSONResponse(status_code=403, content={"detail": "Request blocked by firewall."})

        # 6. Optional/Required mTLS enforcement for /admin/* endpoints
        if settings.mtls_mode == "required" and path.startswith("/admin"):
            ok, reason = verify_mtls_headers(request, settings.mtls_allowed_cns)
            if not ok:
                security_state.mtls_rejected_count += 1
                security_state.blocked_count += 1
                record_audit_event(
                    action="mtls_rejected",
                    resource=path,
                    ip=ip,
                    status_code=403,
                    request_id=request_id,
                    metadata={"reason": reason},
                )
                return JSONResponse(status_code=403, content={"detail": f"mTLS verification failed: {reason}"})

        response = await call_next(request)
        latency_ms = round((time.perf_counter() - start) * 1000, 2)

        # Security headers & observability metadata
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Served-By-Region"] = settings.primary_region
        response.headers["X-RateLimit-Limit"] = str(settings.rate_limit_max_requests)
        response.headers["X-RateLimit-Remaining"] = str(rate_remaining)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(self), geolocation=(self), microphone=()"
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

        if path.startswith(("/admin", "/users", "/residues", "/officer", "/platform/signed-urls")):
            record_audit_event(
                action=f"{request.method} {path}",
                resource=path,
                ip=ip,
                status_code=response.status_code,
                latency_ms=latency_ms,
                request_id=request_id,
            )

        return response
