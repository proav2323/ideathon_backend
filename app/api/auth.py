import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.database.database_models import Users
from app.firebase import get_token_claims, verify_id_token
from app.models.body_data import (
    RegisterUserRequest,
    UpdateUserRequest,
    UserResponse,
    VerifyTokenRequest,
)

router = APIRouter(prefix="/users", tags=["Users & Auth"])

VALID_ROLES = {"farmer", "buyer", "officer"}
VALID_LANGUAGES = {"en", "hi", "pa", "do"}


@router.post("/verify")
def verify_phone_user(data: VerifyTokenRequest, db: Session = Depends(get_db)):
    decoded_token = verify_id_token(data.token)
    phone_number = decoded_token.get("phone_number")
    if not phone_number:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Token does not belong to a phone-authenticated user.",
        )

    user = db.query(Users).filter(Users.phone == phone_number).first()
    return {
        "uid": decoded_token.get("uid"),
        "phone_number": phone_number,
        "signed_in": user is not None,
        "user": UserResponse.model_validate(user).model_dump() if user else None,
    }


@router.post("/signUp", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def sign_up_user(data: RegisterUserRequest, db: Session = Depends(get_db)):
    decoded_token = verify_id_token(data.id_token)
    phone_number = decoded_token.get("phone_number")
    uid = decoded_token.get("uid")

    if not phone_number or not uid:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Token does not contain a valid phone number and uid.",
        )

    existing = db.query(Users).filter((Users.phone == phone_number) | (Users.id == uid)).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this phone number already exists.",
        )

    role = data.role.strip().lower()
    if role not in VALID_ROLES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid role '{data.role}'. Allowed: {sorted(VALID_ROLES)}",
        )

    language = data.language.strip().lower()
    if language not in VALID_LANGUAGES:
        language = "en"

    user = Users(
        id=uid,
        name=data.name.strip(),
        phone=phone_number,
        role=role,
        language=language,
        village=data.village.strip() if data.village else None,
        created_at=dt.datetime.now(dt.timezone.utc).replace(tzinfo=None),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _get_current_user(claims: dict, db: Session) -> Users:
    phone_number = claims.get("phone_number")
    uid = claims.get("uid")
    user = None
    if uid:
        user = db.query(Users).filter(Users.id == uid).first()
    if not user and phone_number:
        user = db.query(Users).filter(Users.phone == phone_number).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found. Please sign up first.")
    return user


@router.get("", response_model=UserResponse)
@router.get("/me", response_model=UserResponse)
def get_current_user_route(claims: dict = Depends(get_token_claims), db: Session = Depends(get_db)):
    return _get_current_user(claims, db)


@router.patch("/me", response_model=UserResponse)
def update_current_user(
    data: UpdateUserRequest,
    claims: dict = Depends(get_token_claims),
    db: Session = Depends(get_db),
):
    user = _get_current_user(claims, db)
    if data.name is not None:
        user.name = data.name.strip()
    if data.language is not None:
        lang = data.language.strip().lower()
        if lang not in VALID_LANGUAGES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid language '{data.language}'. Allowed: {sorted(VALID_LANGUAGES)}",
            )
        user.language = lang
    if data.village is not None:
        user.village = data.village.strip()
    db.commit()
    db.refresh(user)
    return user