from pydantic import BaseModel

class Diagnosis(BaseModel):
    id: str
    farm_id: str
    image_url: str
    diseases: list[str]
    confidence: int
    severity: str
    created_at: Date