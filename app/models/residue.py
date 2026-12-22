from pydantic import BaseModel

class Residue(BaseModel):
    id: str
    farm_id: str
    crop_type: str
    quantity_kg: float
    health_status: str
    availibillity_date: str
    allowed_outlets: JSON