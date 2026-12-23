import datetime as dt
from typing import Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.database.database_models import Advisories, Diagnosis, Farms, Residues
from app.firebase import get_optional_token_claims
from app.models.body_data import AdvisoryResponse, CreateAdvisoryRequest
from app.services.geo import build_geojson_feature_collection, cluster_outbreaks, haversine_km

router = APIRouter(tags=["Officer Dashboard & Advisories"])


def _diagnosis_to_map_item(d: Diagnosis) -> dict:
    return {
        "id": d.id,
        "farm_id": d.farm_id,
        "crop_type": d.crop_type,
        "diagnosis_type": d.diagnosis_type,
        "issue_name": d.issue_name,
        "severity": d.severity,
        "health_status": d.health_status,
        "is_invasive": d.is_invasive,
        "confidence": d.confidence,
        "village": d.village,
        "image_url": d.image_url,
        "latitude": d.latitude,
        "longitude": d.longitude,
        "created_at": d.created_at.isoformat() if d.created_at else None,
    }


def _query_geolocated_diagnoses(
    db: Session,
    crop_type: Optional[str] = None,
    diagnosis_type: Optional[str] = None,
    health_status: Optional[str] = None,
    severity: Optional[str] = None,
    days: Optional[int] = None,
) -> list[Diagnosis]:
    query = db.query(Diagnosis).filter(Diagnosis.latitude.isnot(None), Diagnosis.longitude.isnot(None))
    if crop_type:
        query = query.filter(Diagnosis.crop_type == crop_type.strip().lower())
    if diagnosis_type:
        query = query.filter(Diagnosis.diagnosis_type == diagnosis_type.strip().lower())
    if health_status:
        query = query.filter(Diagnosis.health_status == health_status.strip().lower())
    if severity:
        query = query.filter(Diagnosis.severity == severity.strip().lower())
    if days is not None:
        cutoff = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) - dt.timedelta(days=days)
        query = query.filter(Diagnosis.created_at >= cutoff)
    return query.order_by(Diagnosis.created_at.desc()).all()


@router.get("/officer/outbreaks")
def get_outbreaks_geojson(
    crop_type: Optional[str] = Query(default=None),
    diagnosis_type: Optional[str] = Query(default=None),
    health_status: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    days: Optional[int] = Query(default=None, ge=1, le=365),
    db: Session = Depends(get_db),
):
    """MapLibre-ready GeoJSON FeatureCollection of all geo-tagged crop scans."""
    rows = _query_geolocated_diagnoses(db, crop_type, diagnosis_type, health_status, severity, days)
    return build_geojson_feature_collection(_diagnosis_to_map_item(d) for d in rows)


@router.get("/officer/clusters")
def get_outbreak_clusters(
    radius_km: float = Query(default=5.0, gt=0.5, le=100),
    only_issues: bool = Query(default=True),
    days: Optional[int] = Query(default=30, ge=1, le=365),
    db: Session = Depends(get_db),
):
    """Cluster nearby disease/invasive scans into village outbreak hotspots."""
    health_filter = "contaminated" if only_issues else None
    rows = _query_geolocated_diagnoses(db, health_status=health_filter, days=days)
    items = [_diagnosis_to_map_item(d) for d in rows]
    clusters = cluster_outbreaks(items, radius_km=radius_km)
    return {
        "radius_km": radius_km,
        "total_points": len(items),
        "cluster_count": len(clusters),
        "clusters": clusters,
    }


@router.get("/officer/stats")
def get_officer_stats(db: Session = Depends(get_db)):
    """High-level KPI summary for the officer dashboard."""
    diagnoses = db.query(Diagnosis).all()
    residues = db.query(Residues).all()
    farms_count = db.query(Farms).count()
    advisories_count = db.query(Advisories).count()

    contaminated_scans = sum(1 for d in diagnoses if d.health_status == "contaminated")
    clean_scans = sum(1 for d in diagnoses if d.health_status == "clean")
    invasive_alerts = sum(1 for d in diagnoses if d.is_invasive)

    clean_residue_kg = sum(r.quantity_kg for r in residues if r.health_status == "clean")
    contaminated_residue_kg = sum(r.quantity_kg for r in residues if r.health_status == "contaminated")

    villages_affected = sorted({d.village for d in diagnoses if d.village and d.health_status == "contaminated"})

    return {
        "total_farms": farms_count,
        "total_scans": len(diagnoses),
        "clean_scans": clean_scans,
        "contaminated_scans": contaminated_scans,
        "invasive_alerts": invasive_alerts,
        "active_advisories": advisories_count,
        "affected_villages": villages_affected,
        "residue_kg_routed": {
            "clean_kg": round(clean_residue_kg, 2),
            "contaminated_diverted_kg": round(contaminated_residue_kg, 2),
            "total_kg": round(clean_residue_kg + contaminated_residue_kg, 2),
        },
        # Rough illustrative metric: ~1.5 kg CO2e avoided per kg paddy/wheat straw diverted from burning
        "estimated_co2e_saved_kg": round((clean_residue_kg + contaminated_residue_kg) * 1.5, 1),
    }


@router.post("/officer/advisories", response_model=AdvisoryResponse, status_code=status.HTTP_201_CREATED)
def create_advisory(
    data: CreateAdvisoryRequest,
    claims: Optional[dict] = Depends(get_optional_token_claims),
    db: Session = Depends(get_db),
):
    if isinstance(data.message, str):
        message_dict = {lang: data.message for lang in ("en", "hi", "pa", "do")}
    else:
        en_text = data.message.get("en") or next(iter(data.message.values()), "")
        message_dict = {lang: data.message.get(lang, en_text) for lang in ("en", "hi", "pa", "do")}

    advisory = Advisories(
        id=str(uuid.uuid4()),
        officer_id=claims.get("uid") if claims else None,
        title=data.title.strip(),
        issue_name=data.issue_name.strip(),
        crop_type=data.crop_type.strip().lower(),
        severity=data.severity.strip().lower(),
        village=data.village.strip(),
        radius_km=data.radius_km,
        latitude=data.latitude,
        longitude=data.longitude,
        message=message_dict,
        created_at=dt.datetime.now(dt.timezone.utc).replace(tzinfo=None),
    )
    db.add(advisory)
    db.commit()
    db.refresh(advisory)
    return AdvisoryResponse.model_validate(advisory)


@router.get("/advisories", response_model=list[AdvisoryResponse])
def get_advisories(
    latitude: Optional[float] = Query(default=None, ge=-90, le=90),
    longitude: Optional[float] = Query(default=None, ge=-180, le=180),
    radius_km: Optional[float] = Query(default=None, gt=0, le=200),
    crop_type: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    query = db.query(Advisories)
    if crop_type:
        query = query.filter(Advisories.crop_type == crop_type.strip().lower())
    rows = query.order_by(Advisories.created_at.desc()).all()

    results: list[AdvisoryResponse] = []
    for adv in rows:
        item = AdvisoryResponse.model_validate(adv)
        if latitude is not None and longitude is not None:
            dist = haversine_km(latitude, longitude, adv.latitude, adv.longitude)
            effective_radius = radius_km if radius_km is not None else adv.radius_km
            if dist > effective_radius:
                continue
            item.distance_km = dist
        results.append(item)

    if latitude is not None and longitude is not None:
        results.sort(key=lambda a: a.distance_km if a.distance_km is not None else 9999.0)
    return results
