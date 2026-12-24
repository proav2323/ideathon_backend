import datetime as dt
import os
from pathlib import Path
from typing import Optional
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.database import get_db
from app.database.database_models import Diagnosis, Farms, Users
from app.firebase import get_optional_token_claims, get_token_claims
from app.models.body_data import DiagnosisResponse
from app.services.gemini_vision import analyze_crop_image

router = APIRouter(prefix="/diagnosis", tags=["Diagnosis & AI"])

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic"}

def _resolve_user_from_claims(claims: dict, db: Session) -> Users:
    uid = claims.get("uid")
    phone = claims.get("phone_number")
    user = db.query(Users).filter(Users.id == uid).first() if uid else None
    if not user and phone:
        user = db.query(Users).filter(Users.phone == phone).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return user


@router.post("/upload", response_model=DiagnosisResponse, status_code=status.HTTP_201_CREATED)
async def upload_and_diagnose(
    request: Request,
    file: UploadFile = File(...),
    farm_id: Optional[str] = Form(default=None),
    crop_type: Optional[str] = Form(default=None),
    latitude: Optional[float] = Form(default=None),
    longitude: Optional[float] = Form(default=None),
    village: Optional[str] = Form(default=None),
    language: str = Form(default="en"),
    claims: Optional[dict] = Depends(get_optional_token_claims),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    os.makedirs(settings.upload_dir, exist_ok=True)

    original_name = file.filename or "upload.jpg"
    ext = os.path.splitext(original_name)[1].lower() or ".jpg"
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported image format '{ext}'. Allowed: {sorted(ALLOWED_EXTENSIONS)}",
        )

    # Resolve optional farm & user metadata
    farm = None
    if farm_id:
        farm = db.query(Farms).filter(Farms.id == farm_id).first()
        if not farm:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Farm not found.")

    user_id = None
    if claims:
        user = db.query(Users).filter(Users.id == claims.get("uid")).first()
        if not user and claims.get("phone_number"):
            user = db.query(Users).filter(Users.phone == claims["phone_number"]).first()
        if user:
            user_id = user.id
    elif farm:
        user_id = farm.user_id

    # Fallback GPS and village from farm if not explicitly sent
    final_lat = latitude if latitude is not None else (farm.latitude if farm else None)
    final_lon = longitude if longitude is not None else (farm.longitude if farm else None)
    final_village = village.strip() if village else (farm.village if farm else None)
    crop_hint = crop_type or (farm.crop_type if farm else None)

    unique_filename = f"{uuid.uuid4()}{ext}"
    file_path = Path(settings.upload_dir) / unique_filename

    max_bytes = settings.max_upload_mb * 1024 * 1024
    total_bytes = 0
    with open(file_path, "wb") as buffer:
        while chunk := await file.read(1024 * 1024):
            total_bytes += len(chunk)
            if total_bytes > max_bytes:
                buffer.close()
                file_path.unlink(missing_ok=True)
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=f"Image exceeds max allowed size of {settings.max_upload_mb}MB.",
                )
            buffer.write(chunk)

    if total_bytes == 0:
        file_path.unlink(missing_ok=True)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")

    ai_result = await analyze_crop_image(
        file_path=file_path,
        filename=original_name,
        crop_hint=crop_hint,
        preferred_language=language.strip().lower(),
    )

    base_url = str(request.base_url).rstrip("/")
    public_url = f"{base_url}/uploads/{unique_filename}"
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)

    diagnosis = Diagnosis(
        id=str(uuid.uuid4()),
        farm_id=farm.id if farm else None,
        user_id=user_id,
        image_url=public_url,
        crop_type=ai_result["crop_type"],
        diagnosis_type=ai_result["diagnosis_type"],
        issue_name=ai_result["issue_name"],
        diseases=ai_result["diseases"],
        confidence=ai_result["confidence"],
        severity=ai_result["severity"],
        health_status=ai_result["health_status"],
        is_invasive=ai_result["is_invasive"],
        allowed_outlets=ai_result["allowed_outlets"],
        blocked_outlets=ai_result["blocked_outlets"],
        summary=ai_result["summary"],
        treatment_steps=ai_result["treatment_steps"],
        residue_advice=ai_result["residue_advice"],
        latitude=final_lat,
        longitude=final_lon,
        village=final_village,
        ai_provider=ai_result["ai_provider"],
        created_at=now,
        updated_at=now,
    )
    db.add(diagnosis)
    db.commit()
    db.refresh(diagnosis)
    return diagnosis


@router.get("", response_model=list[DiagnosisResponse])
def list_diagnoses(
    claims: dict = Depends(get_token_claims),
    health_status: Optional[str] = Query(default=None),
    diagnosis_type: Optional[str] = Query(default=None),
    crop_type: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    
    user = _resolve_user_from_claims(claims=claims, db=db)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"user not found")
    
    query = db.query(Diagnosis)
    query.filter(Diagnosis.user_id == user.id)
    if health_status:
        query = query.filter(Diagnosis.health_status == health_status.strip().lower())
    if diagnosis_type:
        query = query.filter(Diagnosis.diagnosis_type == diagnosis_type.strip().lower())
    if crop_type:
        query = query.filter(Diagnosis.crop_type == crop_type.strip().lower())
    return query.order_by(Diagnosis.created_at.desc()).limit(limit).all()


@router.get("/history/{farm_id}", response_model=list[DiagnosisResponse])
def get_farm_diagnosis_history(farm_id: str, db: Session = Depends(get_db)):
    records = (
        db.query(Diagnosis)
        .filter(Diagnosis.farm_id == farm_id)
        .order_by(Diagnosis.created_at.desc())
        .all()
    )
    return records


@router.get("/{diagnosis_id}", response_model=DiagnosisResponse)
def get_diagnosis_by_id(diagnosis_id: str, db: Session = Depends(get_db)):
    diagnosis = db.query(Diagnosis).filter(Diagnosis.id == diagnosis_id).first()
    if not diagnosis:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Diagnosis record not found.")
    return diagnosis