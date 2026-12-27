"""Expiring HMAC-SHA256 signed URLs for uploads and protected downloads."""

from __future__ import annotations

import hashlib
import hmac
import time
from urllib.parse import urlencode

from app.config import get_settings


def _get_signing_secret() -> bytes:
    settings = get_settings()
    return (settings.signed_url_secret or "cropcycle-dev-signing-secret").encode("utf-8")


def _compute_signature(resource: str, expires_at: int, scope: str) -> str:
    payload = f"{resource}|{expires_at}|{scope}".encode("utf-8")
    return hmac.new(_get_signing_secret(), payload, hashlib.sha256).hexdigest()


def create_signed_url(
    base_url: str,
    resource: str,
    ttl_seconds: int = 300,
    scope: str = "read",
) -> dict[str, object]:
    """Generate a signed URL that expires after ttl_seconds."""
    clamped_ttl = max(10, min(ttl_seconds, 86400))
    expires_at = int(time.time()) + clamped_ttl
    sig = _compute_signature(resource=resource, expires_at=expires_at, scope=scope)
    query = urlencode({"resource": resource, "exp": expires_at, "scope": scope, "sig": sig})
    url = f"{base_url.rstrip('/')}/platform/signed-urls/verify?{query}"
    return {
        "url": url,
        "resource": resource,
        "scope": scope,
        "expires_at": expires_at,
        "ttl_seconds": clamped_ttl,
        "signature": sig,
    }


def verify_signed_url(resource: str, expires_at: int, scope: str, signature: str) -> tuple[bool, str]:
    """Verify expiration and signature in constant time."""
    if expires_at < int(time.time()):
        return False, "Signed URL has expired."
    expected = _compute_signature(resource=resource, expires_at=expires_at, scope=scope)
    if not hmac.compare_digest(expected, signature):
        return False, "Invalid signature."
    return True, "valid"
