from pydantic import BaseModel
import datetime as dt
import json

class verify_number(BaseModel):
    token: str

class register_user_data(BaseModel):
    name: str
    role: str
    language: str
    phone_number: str
    id_token: str

class add_farm_data(BaseModel):
    user_id: str
    crop_stage: str
    crop_type: str
    area: float
    long: float
    lat: float

class pred_data(BaseModel):
    crop: str
    latitude: float
    longitude: float

class add_residue_data(BaseModel):
    farm_id: str
    crop_type: str
    quantity_kg: float
    health_status: str
    availibillity_date: dt.date
    allowed_outlets: dict

class create_buyer_data(BaseModel):
    user_id: str
    buyer_type: str
    required_crop: str
    required_quantity: float
    long: float
    lat: float

class find_buyer(BaseModel):
    crop_type: str