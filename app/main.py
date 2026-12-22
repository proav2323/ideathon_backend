from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session
from typing import Annotated

from app.database import database_models
from app.database import database

database_models.Base.metadata.create_all(bind=database.engine)

def get_db():
    db = database.SessionLocal(bind=database.engine)
    try:
        yield db
    finally:
        db.close()

DbSession = Annotated[Session, Depends(get_db)]

app = FastAPI(
    title="Smart Crop Health API",
    description="Crop diagnosis and residue platform",
    version="1.0.0"
)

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