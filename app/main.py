import os
from fastapi import FastAPI, Depends, HTTPException, File, UploadFile, Request, Query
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
from app.models.body_data import verify_number, register_user_data, add_farm_data, pred_data, add_residue_data
from app.api.auth import verify_phone_user, sign_up, getUser
from app.api.farms import create_farms, get_user_farms, get_user_farms_id
from app.api.diagnosis import upload_photo, get_diagnosis_by_id, get_farm_diagnosis_history
from app.api.weather import get_weather, predict_outbreak, predict_outbreak_today
from app.api.residue import create_residue, get_available_residues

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

UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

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

@app.get("/users")
def getUserRoute(credentials: HTTPAuthorizationCredentials = Depends(security)):
    return getUser(credentials.credentials)

@app.post("/farms/add")
def register_farm_route(data: add_farm_data):
    return create_farms(data)

@app.get("/farms/")
def get_user_farms_route(credentials: HTTPAuthorizationCredentials = Depends(security)):
    return get_user_farms(credentials.credentials,)

@app.get("/farms/{id}")
def get_farms_id_route(id: str):
    return get_user_farms_id(id)

@app.post("/diagnosis/upload")
async def upload_photo_diagnosis_route(request: Request, file: UploadFile = File(...)):
    return await upload_photo(UPLOAD_DIR=UPLOAD_DIR, request=request, file=file)

@app.get("/diagnosis/{id}")
def get_daignosis_id_route(id: str):
    return get_diagnosis_by_id(id)

@app.get("/diagnosis/history/{id}")
def get_diagnosis_history_route(id: str):
    return get_farm_diagnosis_history(farm_id=id)

@app.get("/weather")
async def get_weather_route(latitude: float = Query(..., ge=-90, le=90), longitude: float = Query(..., ge=-180, le=180)):
    data = await get_weather(latitude=latitude, longitude=longitude)
    return {
        "latitude": latitude,
        "longitude": longitude,
        "current_weather": data["current"],
        "forecast": data["daily"]
    }

@app.get("/weather/predictions")
async def get_weather_predictions(data: pred_data):
    return await predict_outbreak(data.crop, data.latitude, data.longitude)

@app.get("/weather/todayPrediction")
async def get_weather_predictions(data: pred_data):
    return await predict_outbreak_today(data.crop, data.latitude, data.longitude)

@app.post("/residues/create")
def create_residues_route(data: add_residue_data):
    return create_residue(data)

@app.get("/residues")
def get_avaialble_residues_route():
    return get_available_residues()