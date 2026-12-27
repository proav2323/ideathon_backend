"""Platform API: Admin Gateway, Security Controls, Signed URLs, Quotas, Priority Queues, SSE, Discovery."""

from __future__ import annotations

import asyncio
from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.config import get_settings
from app.infra.cache import stampede_cache
from app.infra.discovery import region_failover, service_registry
from app.infra.events import event_broadcaster
from app.infra.priority_queue import priority_queue
from app.infra.quota import quota_manager
from app.security.audit import list_audit_events, record_audit_event
from app.security.encryption import decrypt_field, encrypt_field
from app.security.firewall import get_client_ip, security_state
from app.security.signed_urls import create_signed_url, verify_signed_url
from app.security.ssrf import SSRFError, validate_outbound_url

platform_router = APIRouter(prefix="/platform", tags=["Platform & Security"])
admin_router = APIRouter(prefix="/admin", tags=["Admin Gateway"])
events_router = APIRouter(prefix="/events", tags=["Event Streaming"])


# --- Admin Gateway Auth Dependency ---
def require_admin_key(x_admin_key: Optional[str] = Header(default=None, alias="X-Admin-Key")) -> str:
    settings = get_settings()
    if settings.admin_api_key and x_admin_key != settings.admin_api_key:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing admin gateway credentials.",
        )
    return "admin-gateway"


# --- Request Models ---
class ValidateUrlRequest(BaseModel):
    url: str = Field(..., min_length=4, max_length=2048)
    enforce_egress_allowlist: bool = True


class EncryptRequest(BaseModel):
    value: str = Field(..., min_length=1, max_length=5000)


class SignedUrlRequest(BaseModel):
    resource: str = Field(..., min_length=1, max_length=500)
    ttl_seconds: int = Field(default=300, ge=10, le=86400)
    scope: str = Field(default="read")


class EnqueueJobRequest(BaseModel):
    job_type: str = Field(..., description="payment | alert | listing | analytics")
    priority: Optional[str] = None
    payload: dict[str, Any] = Field(default_factory=dict)


class PublishEventRequest(BaseModel):
    event_type: str = Field(default="notification")
    data: dict[str, Any] = Field(default_factory=dict)


class ServiceRegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    url: str = Field(..., min_length=5, max_length=500)
    region: str = "ap-south-1"
    version: str = "1.0.0"
    ttl_seconds: int = 60


class IpControlRequest(BaseModel):
    ip: str = Field(..., min_length=3, max_length=64)
    duration_seconds: int = Field(default=300, ge=10, le=86400)


class QuotaTierRequest(BaseModel):
    customer_id: str = Field(..., min_length=1, max_length=120)
    tier: str = Field(..., description="free | standard | pro")


# --- Public Platform Endpoints ---

@platform_router.get("/overview")
def platform_overview():
    settings = get_settings()
    return {
        "firewall": security_state.stats(),
        "regions": region_failover.status(),
        "cache": stampede_cache.stats(),
        "queue": {
            "queued_count": priority_queue.snapshot()["queued_count"],
            "priority_order": priority_queue.snapshot()["priority_order"],
        },
        "services": service_registry.list_services(),
        "egress_allowlist": settings.allowed_egress_hosts,
        "mtls_mode": settings.mtls_mode,
        "recent_events": event_broadcaster.recent(limit=10),
    }


@platform_router.post("/ssrf/check")
def check_outbound_url(body: ValidateUrlRequest, request: Request):
    try:
        result = validate_outbound_url(body.url, enforce_egress_allowlist=body.enforce_egress_allowlist)
        return result
    except SSRFError as exc:
        record_audit_event(
            action="ssrf_or_egress_blocked",
            resource=body.url,
            ip=get_client_ip(request),
            status_code=403,
            metadata={"reason": str(exc)},
        )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@platform_router.post("/encrypt")
def encrypt_demo(body: EncryptRequest):
    encrypted = encrypt_field(body.value)
    return {"encrypted": encrypted, "algorithm": "Fernet (AES-128-CBC + HMAC-SHA256)"}


@platform_router.post("/decrypt")
def decrypt_demo(body: EncryptRequest):
    return {"decrypted": decrypt_field(body.value)}


@platform_router.post("/signed-urls")
def generate_signed_url(body: SignedUrlRequest, request: Request):
    base_url = str(request.base_url).rstrip("/")
    signed = create_signed_url(
        base_url=base_url,
        resource=body.resource,
        ttl_seconds=body.ttl_seconds,
        scope=body.scope,
    )
    event_broadcaster.publish("signed_url_created", {"resource": body.resource, "expires_at": signed["expires_at"]})
    return signed


@platform_router.get("/signed-urls/verify")
def verify_signed_url_route(
    resource: str = Query(...),
    exp: int = Query(...),
    scope: str = Query(default="read"),
    sig: str = Query(...),
):
    ok, reason = verify_signed_url(resource=resource, expires_at=exp, scope=scope, signature=sig)
    if not ok:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason)
    return {"valid": True, "resource": resource, "scope": scope, "expires_at": exp}


@platform_router.get("/quota/{customer_id}")
def get_customer_quota(customer_id: str):
    return quota_manager.get_status(customer_id)


@platform_router.post("/quota/{customer_id}/consume")
def consume_customer_quota(customer_id: str, cost: int = Query(default=1, ge=1, le=50)):
    ok, status_data = quota_manager.consume(customer_id, cost=cost)
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Customer quota exceeded. Upgrade tier or wait for reset.",
            headers={
                "X-Quota-Limit": str(status_data["limit"]),
                "X-Quota-Remaining": "0",
                "X-Quota-Reset": str(status_data["reset_at"]),
            },
        )
    return status_data


@platform_router.get("/cache/demo")
async def cache_stampede_demo(key: str = Query(default="district_summary")):
    async def _expensive_loader() -> dict[str, Any]:
        await asyncio.sleep(0.15)
        return {"key": key, "active_region": region_failover.select_active_region(), "computed": True}

    value, source = await stampede_cache.get_or_compute(key, _expensive_loader, ttl_seconds=30)
    return {"source": source, "data": value, "stats": stampede_cache.stats()}


@platform_router.post("/queue/enqueue")
def enqueue_priority_job(body: EnqueueJobRequest):
    job = priority_queue.enqueue(job_type=body.job_type, payload=body.payload, priority=body.priority)
    event_broadcaster.publish("queue_job_enqueued", job)
    return job


@platform_router.post("/queue/process")
def process_priority_jobs(limit: int = Query(default=10, ge=1, le=50)):
    processed = priority_queue.process_all(limit=limit)
    if processed:
        event_broadcaster.publish("queue_jobs_processed", {"count": len(processed), "order": [j["job_type"] for j in processed]})
    return {"processed_count": len(processed), "processed": processed, "snapshot": priority_queue.snapshot()}


@platform_router.get("/queue")
def get_queue_status():
    return priority_queue.snapshot()


@platform_router.get("/services")
def list_registered_services():
    return {"services": service_registry.list_services()}


@platform_router.post("/services/register")
def register_service(body: ServiceRegisterRequest):
    # Enforce SSRF/egress validation on service URL? Allow https/http with public check when not localhost
    service = service_registry.register(
        name=body.name,
        url=body.url,
        region=body.region,
        version=body.version,
        ttl_seconds=body.ttl_seconds,
    )
    event_broadcaster.publish("service_registered", {"name": service["name"], "region": service["region"]})
    return service


@platform_router.post("/services/{name}/heartbeat")
def heartbeat_service(name: str):
    service = service_registry.heartbeat(name)
    if not service:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Service not found.")
    return service


@platform_router.get("/regions")
def get_regions_status():
    return region_failover.status()


@platform_router.post("/regions/{region}/simulate-failure")
def simulate_region_failure(region: str):
    region_failover.record_failure(region)
    status_data = region_failover.status()
    event_broadcaster.publish("region_failover_update", status_data)
    return status_data


@platform_router.post("/regions/{region}/recover")
def recover_region(region: str):
    region_failover.record_success(region)
    status_data = region_failover.status()
    event_broadcaster.publish("region_failover_update", status_data)
    return status_data


# --- Real-time SSE Event Streaming ---

@events_router.get("/stream")
async def stream_events():
    return StreamingResponse(
        event_broadcaster.stream(heartbeat_seconds=15),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@events_router.post("/publish")
def publish_event(body: PublishEventRequest):
    return event_broadcaster.publish(body.event_type, body.data)


@events_router.get("/recent")
def get_recent_events(limit: int = Query(default=20, ge=1, le=50)):
    return {"events": event_broadcaster.recent(limit=limit)}


# --- Admin Gateway Endpoints (API Key + optional mTLS protected) ---

@admin_router.get("/status")
def admin_status(_admin: str = Depends(require_admin_key)):
    return {
        "gateway": "online",
        "firewall": security_state.stats(),
        "regions": region_failover.status(),
        "quotas": quota_manager.list_all(),
        "services": service_registry.list_services(),
        "cache": stampede_cache.stats(),
        "queue": priority_queue.snapshot(),
    }


@admin_router.get("/audit")
def admin_audit_trail(
    limit: int = Query(default=100, ge=1, le=500),
    action: Optional[str] = Query(default=None),
    _admin: str = Depends(require_admin_key),
):
    return {"events": list_audit_events(limit=limit, action_filter=action)}


@admin_router.post("/firewall/ban")
def admin_ban_ip(body: IpControlRequest, _admin: str = Depends(require_admin_key)):
    security_state.manual_denylist.add(body.ip)
    security_state.ban_ip(body.ip, seconds=body.duration_seconds)
    record_audit_event(action="admin_ban_ip", resource=body.ip, role="admin", metadata={"duration": body.duration_seconds})
    return {"banned": True, "ip": body.ip}


@admin_router.post("/firewall/unban")
def admin_unban_ip(body: IpControlRequest, _admin: str = Depends(require_admin_key)):
    security_state.unban_ip(body.ip)
    record_audit_event(action="admin_unban_ip", resource=body.ip, role="admin")
    return {"banned": False, "ip": body.ip}


@admin_router.post("/quota/tier")
def admin_set_quota_tier(body: QuotaTierRequest, _admin: str = Depends(require_admin_key)):
    try:
        updated = quota_manager.set_tier(body.customer_id, body.tier)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    record_audit_event(
        action="admin_set_quota_tier",
        resource=body.customer_id,
        role="admin",
        metadata={"tier": body.tier},
    )
    return updated
