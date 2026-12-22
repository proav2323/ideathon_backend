from pydantic import BaseModel

class Buyers(BaseModel):
    id: str
    user_id: str
    buyer_type: str
    required_crop: str
    required_quantity: float
    longitude: float
    latitude: float