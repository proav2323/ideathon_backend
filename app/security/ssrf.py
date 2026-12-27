"""SSRF protection and outbound egress allowlist validation."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

from app.config import get_settings

BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata.goog",
}

ALLOWED_SCHEMES = {"https", "http"}


class SSRFError(ValueError):
    """Raised when an outbound URL fails SSRF or egress validation."""


def _is_blocked_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_outbound_url(url: str, enforce_egress_allowlist: bool = True) -> dict[str, object]:
    """Validate an outbound URL against SSRF rules and the egress host allowlist."""
    settings = get_settings()
    parsed = urlparse(url.strip())

    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        raise SSRFError(f"Blocked URL scheme '{parsed.scheme}'. Only HTTP/HTTPS allowed.")

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        raise SSRFError("URL is missing a valid hostname.")

    if hostname in BLOCKED_HOSTNAMES:
        raise SSRFError(f"Blocked internal hostname '{hostname}'.")

    # Egress domain allowlist check
    if enforce_egress_allowlist and settings.allowed_egress_hosts:
        allowed = any(
            hostname == host or hostname.endswith(f".{host}")
            for host in settings.allowed_egress_hosts
        )
        if not allowed:
            raise SSRFError(f"Egress denied: '{hostname}' is not in ALLOWED_EGRESS_HOSTS.")

    # Direct IP literal check
    try:
        if _is_blocked_ip(hostname):
            raise SSRFError(f"Blocked private/reserved IP address '{hostname}'.")
        return {"url": url, "hostname": hostname, "resolved_ips": [hostname], "allowed": True}
    except ValueError:
        pass

    # DNS resolution check (guards against DNS pointing to internal/metadata IPs)
    resolved_ips: list[str] = []
    try:
        infos = socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
        for info in infos:
            ip_str = info[4][0]
            if _is_blocked_ip(ip_str):
                raise SSRFError(f"Hostname '{hostname}' resolves to blocked internal IP '{ip_str}'.")
            if ip_str not in resolved_ips:
                resolved_ips.append(ip_str)
    except socket.gaierror:
        # In offline/sandboxed environments DNS may not resolve; still enforce hostname allowlist
        resolved_ips = []

    return {
        "url": url,
        "hostname": hostname,
        "resolved_ips": resolved_ips,
        "egress_allowlist_checked": enforce_egress_allowlist,
        "allowed": True,
    }
