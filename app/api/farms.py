import datetime as dt
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.database.database_models import Farms, Users
from app.firebase import get_optional_token_claims, get_token_claims
from app.models.body_data import AddFarmRequest, FarmResponse

router = APIRouter(prefix="/farms", tags=["Farms"])


def _resolve_user_from_claims(claims: dict, db: Session) -> Users:
    uid = claims.get("uid")
    phone = claims.get("phone_number")
    user = db.query(Users).filter(Users.id == uid).first() if uid else None
    if not user and phone:
        user = db.query(Users).filter(Users.phone == phone).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return user


@router.post("/add", response_model=FarmResponse, status_code=status.HTTP_201_CREATED)
def create_farm(
    data: AddFarmRequest,
    claims: Optional[dict] = Depends(get_optional_token_claims),
    db: Session = Depends(get_db),
):
    user_id = None
    if claims:
        user = _resolve_user_from_claims(claims, db)
        user_id = user.id
    elif data.user_id:
        user = db.query(Users).filter(Users.id == data.user_id).first()
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Referenced user_id not found.")
        user_id = user.id
    else:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization token required (or provide a valid user_id for local testing).",
        )

    farm = Farms(
        id=str(uuid.uuid4()),
        user_id=user_id,
        name=data.name.strip() if data.name else None,
        village=data.village.strip() if data.village else None,
        crop_stage=data.crop_stage.strip().lower(),
        crop_type=data.crop_type.strip().lower(),
        area=data.area,
        latitude=data.latitude,
        longitude=data.longitude,
        created_at=dt.datetime.now(dt.timezone.utc).replace(tzinfo=None),
    )
    db.add(farm)
    db.commit()
    db.refresh(farm)
    return farm


@router.get("/", response_model=list[FarmResponse])
def get_user_farms(
    claims: dict = Depends(get_token_claims),
    db: Session = Depends(get_db),
):
    user = _resolve_user_from_claims(claims, db)
    return db.query(Farms).filter(Farms.user_id == user.id).order_by(Farms.created_at.desc()).all()


@router.get("/all", response_model=list[FarmResponse])
def list_all_farms(
    village: Optional[str] = Query(default=None),
    crop_type: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    query = db.query(Farms)
    if village:
        query = query.filter(Farms.village.ilike(f"%{village.strip()}%"))
    if crop_type:
        query = query.filter(Farms.crop_type == crop_type.strip().lower())
    return query.order_by(Farms.created_at.desc()).all()


@router.get("/{farm_id}", response_model=FarmResponse)
def get_farm_by_id(farm_id: str, db: Session = Depends(get_db)):
    farm = db.query(Farms).filter(Farms.id == farm_id).first()
    if not farm:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Farm not found.")
    return farm