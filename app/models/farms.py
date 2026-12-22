from pydantic import BaseModel

class Farms(BaseModel):
    id: str
    user_id: str
    crop_type: str
    area: float
    location: GeoPoint
    longitude: float
    latitude: float
    crop_stage: str