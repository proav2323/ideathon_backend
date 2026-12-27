from contextlib import asynccontextmanager
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api import auth, buyers, diagnosis, farms, officer, platform, residue, weather
from app.config import get_settings
from app.database import database, database_models
from app.firebase import init_firebase
from app.security.firewall import FirewallAndDDoSMiddleware

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    os.makedirs(settings.upload_dir, exist_ok=True)
    database_models.Base.metadata.create_all(bind=database.engine)
    init_firebase()
    yield


app = FastAPI(
    title=settings.app_name,
    description=(
        "Backend API for CropCycle AI: smart crop disease & invasive species detection, "
        "multilingual advisories (EN/HI/PA/DO), strict residue safety routing, "
        "nearby buyer matching, and officer outbreak mapping."
    ),
    version=settings.app_version,
    lifespan=lifespan,
)

app.add_middleware(FirewallAndDDoSMiddleware)
allow_creds = "*" not in settings.cors_origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=allow_creds,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[
        "X-Request-ID",
        "X-Served-By-Region",
        "X-RateLimit-Limit",
        "X-RateLimit-Remaining",
        "X-Quota-Limit",
        "X-Quota-Remaining",
        "X-Quota-Reset",
    ],
)

os.makedirs(settings.upload_dir, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=settings.upload_dir), name="uploads")

app.include_router(auth.router)
app.include_router(farms.router)
app.include_router(diagnosis.router)
app.include_router(residue.router)
app.include_router(buyers.router)
app.include_router(officer.router)
app.include_router(weather.router)
app.include_router(platform.platform_router)
app.include_router(platform.admin_router)
app.include_router(platform.events_router)


@app.get("/")
def home():
    return {
        "message": "CropCycle AI API is running",
        "docs": "/docs",
        "version": settings.app_version,
    }


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "database": "sqlite" if database.is_sqlite else "postgresql",
        "gemini_configured": settings.gemini_api_key is not None,
        "firebase_configured": settings.firebase_credentials_path is not None
        and os.path.exists(settings.firebase_credentials_path),
        "dev_auth_bypass": settings.dev_auth_bypass,
    }