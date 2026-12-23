import datetime as dt
from typing import Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.database.database_models import Buyers, Diagnosis, Farms, ResidueMatches, Residues
from app.models.body_data import (
    AddResidueRequest,
    BuyerResponse,
    ResidueMatchRequest,
    ResidueResponse,
)
from app.services.geo import haversine_km
from app.services.safety_routing import (
    buyer_can_accept_residue,
    determine_outlets,
    estimate_price_per_kg,
    normalize_health_status,
)

router = APIRouter(prefix="/residues", tags=["Residue Marketplace & Safety Routing"])


def _to_residue_response(residue: Residues, safety_note: Optional[str] = None) -> ResidueResponse:
    data = ResidueResponse.model_validate(residue)
    data.safety_note = safety_note
    return data


@router.post("/create", response_model=ResidueResponse, status_code=status.HTTP_201_CREATED)
def create_residue(data: AddResidueRequest, db: Session = Depends(get_db)):
    farm = db.query(Farms).filter(Farms.id == data.farm_id).first()
    if not farm:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Farm not found.")

    linked_diagnosis = None
    if data.diagnosis_id:
        linked_diagnosis = db.query(Diagnosis).filter(Diagnosis.id == data.diagnosis_id).first()
        if not linked_diagnosis:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Referenced diagnosis_id not found.")
    else:
        # Automatically check the farm's most recent diagnosis for safety enforcement
        linked_diagnosis = (
            db.query(Diagnosis)
            .filter(Diagnosis.farm_id == farm.id)
            .order_by(Diagnosis.created_at.desc())
            .first()
        )

    safety_note: Optional[str] = None
    requested_health = normalize_health_status(data.health_status) if data.health_status else None

    if linked_diagnosis:
        diag_health = normalize_health_status(linked_diagnosis.health_status)
        if diag_health == "contaminated":
            if requested_health == "clean":
                safety_note = (
                    "Overridden to 'contaminated' because the latest diagnosis on this field "
                    f"detected '{linked_diagnosis.issue_name}'. Cattle-feed and clean-only buyers are blocked."
                )
            health_status = "contaminated"
        else:
            health_status = requested_health or "clean"
    else:
        # Conservative default: require explicit clean status or diagnosis; otherwise mark clean only if stated
        health_status = requested_health or "contaminated"
        if not requested_health:
            safety_note = "No diagnosis found for this farm; defaulted conservatively to 'contaminated' until scanned."

    outlets = determine_outlets(health_status)
    allowed_outlets = outlets["allowed_outlets"]
    blocked_outlets = outlets["blocked_outlets"]

    if data.requested_outlets:
        rejected = [o for o in data.requested_outlets if o not in allowed_outlets]
        if rejected:
            safety_note = (
                (safety_note + " " if safety_note else "")
                + f"Blocked unsafe outlets for {health_status} residue: {rejected}."
            )

    crop_type = data.crop_type.strip().lower()
    residue = Residues(
        id=str(uuid.uuid4()),
        farm_id=farm.id,
        diagnosis_id=linked_diagnosis.id if linked_diagnosis else None,
        crop_type=crop_type,
        quantity_kg=data.quantity_kg,
        health_status=health_status,
        allowed_outlets=allowed_outlets,
        blocked_outlets=blocked_outlets,
        estimated_price_per_kg=estimate_price_per_kg(crop_type, health_status),
        status="available",
        availability_date=data.availability_date,
        latitude=farm.latitude,
        longitude=farm.longitude,
        village=farm.village,
        created_at=dt.datetime.now(dt.timezone.utc).replace(tzinfo=None),
    )
    db.add(residue)
    db.commit()
    db.refresh(residue)
    return _to_residue_response(residue, safety_note=safety_note)


@router.get("", response_model=list[ResidueResponse])
def get_available_residues(
    crop_type: Optional[str] = Query(default=None),
    health_status: Optional[str] = Query(default=None),
    include_past: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    query = db.query(Residues)
    if not include_past:
        query = query.filter(Residues.availability_date >= dt.date.today())
    if crop_type:
        query = query.filter(Residues.crop_type == crop_type.strip().lower())
    if health_status:
        query = query.filter(Residues.health_status == normalize_health_status(health_status))
    rows = query.order_by(Residues.created_at.desc()).all()
    return [ResidueResponse.model_validate(r) for r in rows]


@router.get("/{residue_id}", response_model=ResidueResponse)
def get_residue_by_id(residue_id: str, db: Session = Depends(get_db)):
    residue = db.query(Residues).filter(Residues.id == residue_id).first()
    if not residue:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Residue listing not found.")
    return ResidueResponse.model_validate(residue)


@router.get("/{residue_id}/matches")
def match_buyers_for_residue(
    residue_id: str,
    max_distance_km: float = Query(default=50.0, gt=0, le=500),
    db: Session = Depends(get_db),
):
    residue = db.query(Residues).filter(Residues.id == residue_id).first()
    if not residue:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Residue listing not found.")

    buyers = db.query(Buyers).all()
    matched: list[dict] = []
    blocked_buyers_count = 0

    for buyer in buyers:
        # HARD SAFETY FILTER: contaminated residue can NEVER be matched to cattle_feed / clean-only buyers
        if not buyer_can_accept_residue(buyer.buyer_type, residue.health_status):
            blocked_buyers_count += 1
            continue

        crop_req = (buyer.required_crop or "any").strip().lower()
        if crop_req not in {"any", "all", residue.crop_type.lower()}:
            continue

        distance = None
        if residue.latitude is not None and residue.longitude is not None:
            distance = haversine_km(residue.latitude, residue.longitude, buyer.latitude, buyer.longitude)
            if distance > max_distance_km:
                continue

        payout = round((buyer.price_per_kg or residue.estimated_price_per_kg) * residue.quantity_kg, 2)
        item = BuyerResponse.model_validate(buyer).model_dump()
        item["distance_km"] = distance
        item["estimated_payout_inr"] = payout
        matched.append(item)

    # Rank nearby first, then highest price per kg
    matched.sort(key=lambda b: (b["distance_km"] if b["distance_km"] is not None else 9999.0, -(b["price_per_kg"] or 0.0)))

    return {
        "residue_id": residue.id,
        "crop_type": residue.crop_type,
        "health_status": residue.health_status,
        "allowed_outlets": residue.allowed_outlets,
        "blocked_outlets": residue.blocked_outlets,
        "blocked_buyers_for_safety": blocked_buyers_count,
        "matches_count": len(matched),
        "matches": matched,
    }


@router.post("/{residue_id}/request", status_code=status.HTTP_201_CREATED)
def request_buyer_pickup(
    residue_id: str,
    data: ResidueMatchRequest,
    db: Session = Depends(get_db),
):
    residue = db.query(Residues).filter(Residues.id == residue_id).first()
    if not residue:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Residue listing not found.")

    buyer = db.query(Buyers).filter(Buyers.id == data.buyer_id).first()
    if not buyer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Buyer not found.")

    # Enforce safety rule at booking time as well!
    if not buyer_can_accept_residue(buyer.buyer_type, residue.health_status):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"SAFETY BLOCK: '{residue.health_status}' residue cannot be routed to "
                f"'{buyer.buyer_type}' buyer '{buyer.name}'. "
                f"Allowed outlets: {residue.allowed_outlets}."
            ),
        )

    distance = 0.0
    if residue.latitude is not None and residue.longitude is not None:
        distance = haversine_km(residue.latitude, residue.longitude, buyer.latitude, buyer.longitude)

    match = ResidueMatches(
        id=str(uuid.uuid4()),
        residue_id=residue.id,
        buyer_id=buyer.id,
        status="requested",
        distance_km=distance,
        offered_price_per_kg=data.offered_price_per_kg if data.offered_price_per_kg is not None else buyer.price_per_kg,
        notes=data.notes,
        created_at=dt.datetime.now(dt.timezone.utc).replace(tzinfo=None),
    )
    residue.status = "matched"
    db.add(match)
    db.commit()
    db.refresh(match)

    return {
        "match_id": match.id,
        "residue_id": residue.id,
        "buyer_id": buyer.id,
        "buyer_name": buyer.name,
        "buyer_type": buyer.buyer_type,
        "distance_km": match.distance_km,
        "offered_price_per_kg": match.offered_price_per_kg,
        "status": match.status,
    }