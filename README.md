# CropCycle AI — Backend (FastAPI)

Smart Crop Health, Invasive Threat & Residue-to-Value platform backend for Chandigarh/Punjab farmers and agriculture officers.

## Quick Start (Local Dev in 2 Minutes)

```bash
cp .env.example .env
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Seed realistic Chandigarh/Punjab demo data (outbreak clusters, buyers, residues, advisories)
python -m app.seed

# Run API server
uvicorn app.main:app --reload --port 8000
```

Interactive Swagger docs: `http://localhost:8000/docs`

### Environment Notes
- **Database**: Defaults to local SQLite (`./cropcycle.db`) for zero-setup dev. Set `DATABASE_URL=postgresql://...` in `.env` for PostgreSQL/PostGIS (Supabase, Neon, Docker).
- **AI Diagnosis (Gemini Vision)**: Set `GEMINI_API_KEY` in `.env` to run live Gemini Vision analysis in English (`en`), Hindi (`hi`), Punjabi (`pa`), and Dogri (`do`). If omitted, the server cleanly falls back to `demo_fallback` so frontend devs can still test the full flow offline.
- **Auth**: Set `FIREBASE_CREDENTIALS_PATH` for real Firebase Phone Auth. For local dev without SMS OTP, keep `DEV_AUTH_BYPASS=true` and pass `Authorization: Bearer dev:+919876500001`.

## Key API Endpoints for Frontend

### Health & Auth
- `GET /health` — DB mode, Gemini/Firebase config status
- `POST /users/verify` — verify Firebase (or `dev:+91...`) token
- `POST /users/signUp` — create user (`farmer` | `buyer` | `officer`, language `en` | `hi` | `pa` | `do`)
- `GET /users/me` / `PATCH /users/me` — profile & language preference

### Farms
- `POST /farms/add` — register a farm plot with GPS
- `GET /farms/` — authenticated user's farms
- `GET /farms/all` — all farms (optional `village`, `crop_type` filter)
- `GET /farms/{farm_id}` — single farm

### AI Diagnosis & Multilingual Advice
- `POST /diagnosis/upload` — multipart upload (`file`, optional `farm_id`, `crop_type`, `latitude`, `longitude`, `village`, `language`). Returns:
  - `diagnosis_type` (`healthy` | `disease` | `invasive`)
  - `health_status` (`clean` | `contaminated`)
  - `allowed_outlets` & `blocked_outlets`
  - `summary`, `treatment_steps`, `residue_advice` in `en`, `hi`, `pa`, `do`
- `GET /diagnosis` — recent scans with filters
- `GET /diagnosis/history/{farm_id}` — farm scan timeline
- `GET /diagnosis/{diagnosis_id}` — single scan

### Residue Marketplace & Strict Safety Routing
- `POST /residues/create` — creates residue listing; **server strictly enforces safety rules** from linked/latest farm diagnosis (contaminated residue can NEVER go to `cattle_feed` or other clean-only buyers)
- `GET /residues` — available listings (`crop_type`, `health_status`, `include_past`)
- `GET /residues/{residue_id}/matches` — nearby compatible buyers ranked by Haversine distance & price (`blocked_buyers_for_safety` included for UI transparency)
- `POST /residues/{residue_id}/request` — request pickup (hard-blocked with `400` if unsafe buyer!)

### Buyers / Outlets
- `POST /buyers/create` — register buyer (`cattle_feed`, `paper_mill`, `packaging`, `mushroom_substrate`, `compost`, `biogas`, `biomass_power`)
- `GET /buyers` — list/filter buyers
- `GET /buyers/nearby?latitude=30.73&longitude=76.78&health_status=clean&crop_type=wheat`
- `GET /buyers/{buyer_id}/requests` & `PATCH /buyers/requests/{match_id}`

### Officer Dashboard & Village Advisories
- `GET /officer/outbreaks` — MapLibre-ready GeoJSON `FeatureCollection` (filters: `crop_type`, `diagnosis_type`, `health_status`, `severity`, `days`)
- `GET /officer/clusters?radius_km=5` — village outbreak clusters with dominant issue, spread risk (`LOW`/`MEDIUM`/`HIGH`), affected villages
- `GET /officer/stats` — KPI dashboard metrics (scans, invasive alerts, residue kg routed, estimated CO₂e saved)
- `POST /officer/advisories` — broadcast village alert
- `GET /advisories?latitude=30.73&longitude=76.78` — farmer's nearby alerts

### Weather & Fungal Risk Forecast (Open-Meteo)
- `GET /weather?latitude=30.7333&longitude=76.7794`
- `GET /weather/predictions?crop=wheat&latitude=30.7333&longitude=76.7794` (7-day risk forecast)
- `GET /weather/todayPrediction?crop=paddy&latitude=30.7333&longitude=76.7794`

## Running Tests
```bash
pytest -q
```
