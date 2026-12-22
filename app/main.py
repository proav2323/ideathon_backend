from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.orm import Session
from typing import Annotated
from app.database import database_models
from app.database import database
import firebase_admin
from firebase_admin import credentials, auth
from pathlib import Path
from app.models.body_data import verify_number, register_user_data
from app.api.auth import verify_phone_user, sign_up

database_models.Base.metadata.create_all(bind=database.engine)

def get_db():
    db = database.SessionLocal(bind=database.engine)
    try:
        yield db
    finally:
        db.close()

DbSession = Annotated[Session, Depends(get_db)]

BASE_DIR = Path(__file__).resolve().parent
cred_path = BASE_DIR / "ideathon-project-5a354-7c6424e6fbe3.json"

cred = credentials.Certificate(str(cred_path))
firebase_admin.initialize_app(cred)

app = FastAPI(
    title="Smart Crop Health API",
    description="Crop diagnosis and residue platform",
    version="1.0.0"
)
security = HTTPBearer()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

@app.get("/")
def home():
    return {
        "message": "Smart Crop Health API is running"
    }

@app.get("/health")
def health():
    return {"status": "healthy"}

@app.post("/users/verify")
def verify(data: verify_number):
    return verify_phone_user(data.token)

@app.post("/users/signUp")
def sign_up_user(data: register_user_data):
    return sign_up(data)