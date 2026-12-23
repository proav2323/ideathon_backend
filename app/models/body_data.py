import datetime as dt
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


# --- Auth & Users ---

class VerifyTokenRequest(BaseModel):
    token: str


class RegisterUserRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    role: str = Field(default="farmer")  # farmer | buyer | officer
    language: str = Field(default="en")  # en | hi | pa | do
    village: Optional[str] = None
    id_token: str


class UpdateUserRequest(BaseModel):
    name: Optional[str] = None
    language: Optional[str] = None
    village: Optional[str] = None


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    phone: str
    role: str
    language: str
    village: Optional[str] = None
    created_at: dt.datetime


# --- Farms ---

class AddFarmRequest(BaseModel):
    name: Optional[str] = None
    village: Optional[str] = None
    crop_stage: str = "vegetative"
    crop_type: str
    area: float = Field(..., gt=0)
    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)
    user_id: Optional[str] = None  # Ignored when auth token is used; kept optional for dev convenience


class FarmResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    name: Optional[str] = None
    village: Optional[str] = None
    crop_stage: str
    crop_type: str
    area: float
    latitude: float
    longitude: float
    created_at: dt.datetime


# --- Diagnosis ---

class DiagnosisResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    farm_id: Optional[str] = None
    user_id: Optional[str] = None
    image_url: str
    crop_type: Optional[str] = None
    diagnosis_type: str
    issue_name: str
    diseases: list[str]
    confidence: float
    severity: str
    health_status: str
    is_invasive: bool
    allowed_outlets: list[str]
    blocked_outlets: list[str]
    summary: dict[str, Any]
    treatment_steps: dict[str, Any]
    residue_advice: dict[str, Any]
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    village: Optional[str] = None
    ai_provider: str
    created_at: dt.datetime


# --- Residues ---

class AddResidueRequest(BaseModel):
    farm_id: str
    diagnosis_id: Optional[str] = None
    crop_type: str
    quantity_kg: float = Field(..., gt=0)
    health_status: Optional[str] = None  # Server verifies against linked/latest diagnosis!
    availability_date: dt.date
    requested_outlets: Optional[list[str]] = None  # Optional client wish-list; server enforces safety!


class ResidueResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    farm_id: str
    diagnosis_id: Optional[str] = None
    crop_type: str
    quantity_kg: float
    health_status: str
    allowed_outlets: list[str]
    blocked_outlets: list[str]
    estimated_price_per_kg: float
    status: str
    availability_date: dt.date
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    village: Optional[str] = None
    created_at: dt.datetime
    safety_note: Optional[str] = None


class ResidueMatchRequest(BaseModel):
    buyer_id: str
    offered_price_per_kg: Optional[float] = None
    notes: Optional[str] = None


class UpdateMatchStatusRequest(BaseModel):
    status: str  # accepted | rejected | collected


# --- Buyers ---

class CreateBuyerRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    phone: Optional[str] = None
    buyer_type: str  # cattle_feed | paper_mill | packaging | mushroom_substrate | compost | biogas | biomass_power
    required_crop: str = "any"
    required_quantity_kg: float = Field(..., ge=0)
    price_per_kg: float = Field(default=0.0, ge=0)
    address: Optional[str] = None
    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)
    user_id: Optional[str] = None


class BuyerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: Optional[str] = None
    name: str
    phone: Optional[str] = None
    buyer_type: str
    required_crop: str
    required_quantity_kg: float
    price_per_kg: float
    accepts_contaminated: bool
    address: Optional[str] = None
    latitude: float
    longitude: float
    verified: bool
    created_at: dt.datetime
    distance_km: Optional[float] = None
    estimated_payout_inr: Optional[float] = None


# --- Officer Advisories ---

class CreateAdvisoryRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    issue_name: str
    crop_type: str
    severity: str = "medium"  # low | medium | high | critical
    village: str
    radius_km: float = Field(default=10.0, gt=0, le=200)
    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)
    message: dict[str, str] | str  # Can pass {"en": "...", "hi": "...", ...} or plain English string


class AdvisoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    officer_id: Optional[str] = None
    title: str
    issue_name: str
    crop_type: str
    severity: str
    village: str
    radius_km: float
    latitude: float
    longitude: float
    message: dict[str, Any]
    created_at: dt.datetime
    distance_km: Optional[float] = None