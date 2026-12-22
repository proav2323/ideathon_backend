from pydantic import BaseModel

class verify_number(BaseModel):
    token: str

class register_user_data(BaseModel):
    name: str
    role: str
    language: str
    phone_number: str
    id_token: str