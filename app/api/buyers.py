import datetime as dt
from typing import Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.database.database_models import Buyers, ResidueMatches
from app.models.body_data import BuyerResponse, CreateBuyerRequest, UpdateMatchStatusRequest
from app.services.geo import haversine_km
from app.services.safety_routing import (
    ALL_OUTLETS,
    buyer_accepts_contaminated,
    buyer_can_accept_residue,
    normalize_buyer_type,
    normalize_health_status,
)

router = APIRouter(prefix="/buyers", tags=["Buyers & Outlets"])

VALID_MATCH_STATUSES = {"accepted", "rejected", "collected"}


@router.post("/create", response_model=BuyerResponse, status_code=status.HTTP_201_CREATED)
def create_buyer(data: CreateBuyerRequest, db: Session = Depends(get_db)):
    buyer_type = normalize_buyer_type(data.buyer_type)
    if buyer_type not in ALL_OUTLETS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid buyer_type '{data.buyer_type}'. Allowed: {list(ALL_OUTLETS)}",
        )

    buyer = Buyers(
        id=str(uuid.uuid4()),
        user_id=data.user_id,
        name=data.name.strip(),
        phone=data.phone.strip() if data.phone else None,
        buyer_type=buyer_type,
        required_crop=data.required_crop.strip().lower(),
        required_quantity_kg=data.required_quantity_kg,
        price_per_kg=data.price_per_kg,
        accepts_contaminated=buyer_accepts_contaminated(buyer_type),
        address=data.address.strip() if data.address else None,
        latitude=data.latitude,
        longitude=data.longitude,
        verified=True,
        created_at=dt.datetime.now(dt.timezone.utc).replace(tzinfo=None),
    )
    db.add(buyer)
    db.commit()
    db.refresh(buyer)
    return BuyerResponse.model_validate(buyer)


@router.get("", response_model=list[BuyerResponse])
def list_buyers(
    crop_type: Optional[str] = Query(default=None),
    buyer_type: Optional[str] = Query(default=None),
    health_status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    query = db.query(Buyers)
    if buyer_type:
        query = query.filter(Buyers.buyer_type == normalize_buyer_type(buyer_type))
    buyers = query.order_by(Buyers.price_per_kg.desc()).all()

    results: list[BuyerResponse] = []
    for buyer in buyers:
        if crop_type:
            req = (buyer.required_crop or "any").lower()
            if req not in {"any", "all", crop_type.strip().lower()}:
                continue
        if health_status and not buyer_can_accept_residue(buyer.buyer_type, normalize_health_status(health_status)):
            continue
        results.append(BuyerResponse.model_validate(buyer))
    return results


@router.get("/nearby", response_model=list[BuyerResponse])
def find_nearby_buyers(
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
    radius_km: float = Query(default=30.0, gt=0, le=500),
    crop_type: Optional[str] = Query(default=None),
    health_status: str = Query(default="clean"),
    db: Session = Depends(get_db),
):
    normalized_health = normalize_health_status(health_status)
    buyers = db.query(Buyers).all()
    results: list[BuyerResponse] = []

    for buyer in buyers:
        if not buyer_can_accept_residue(buyer.buyer_type, normalized_health):
            continue
        if crop_type:
            req = (buyer.required_crop or "any").lower()
            if req not in {"any", "all", crop_type.strip().lower()}:
                continue
        dist = haversine_km(latitude, longitude, buyer.latitude, buyer.longitude)
        if dist > radius_km:
            continue
        item = BuyerResponse.model_validate(buyer)
        item.distance_km = dist
        results.append(item)

    results.sort(key=lambda b: (b.distance_km if b.distance_km is not None else 9999.0, -b.price_per_kg))
    return results


@router.get("/{buyer_id}", response_model=BuyerResponse)
def get_buyer(buyer_id: str, db: Session = Depends(get_db)):
    buyer = db.query(Buyers).filter(Buyers.id == buyer_id).first()
    if not buyer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Buyer not found.")
    return BuyerResponse.model_validate(buyer)


@router.get("/{buyer_id}/requests")
def get_buyer_requests(buyer_id: str, db: Session = Depends(get_db)):
    buyer = db.query(Buyers).filter(Buyers.id == buyer_id).first()
    if not buyer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Buyer not found.")
    matches = (
        db.query(ResidueMatches)
        .filter(ResidueMatches.buyer_id == buyer_id)
        .order_by(ResidueMatches.created_at.desc())
        .all()
    )
    return [
        {
            "id": m.id,
            "residue_id": m.residue_id,
            "status": m.status,
            "distance_km": m.distance_km,
            "offered_price_per_kg": m.offered_price_per_kg,
            "notes": m.notes,
            "created_at": m.created_at,
        }
        for m in matches
    ]


@router.patch("/requests/{match_id}")
def update_match_status(
    match_id: str,
    data: UpdateMatchStatusRequest,
    db: Session = Depends(get_db),
):
    new_status = data.status.strip().lower()
    if new_status not in VALID_MATCH_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid status '{data.status}'. Allowed: {sorted(VALID_MATCH_STATUSES)}",
        )
    match = db.query(ResidueMatches).filter(ResidueMatches.id == match_id).first()
    if not match:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match request not found.")
    match.status = new_status
    if new_status == "collected" and match.residue:
        match.residue.status = "collected"
    db.commit()
    db.refresh(match)
    return {"id": match.id, "status": match.status, "residue_id": match.residue_id}