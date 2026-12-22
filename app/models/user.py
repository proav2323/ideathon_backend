from pydantic import BaseModel

class User(BaseModel):
    id: str
    name: str
    phone: str
    role: str
    language: str