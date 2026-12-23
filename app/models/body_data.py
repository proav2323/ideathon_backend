from pydantic import BaseModel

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