from fastapi import APIRouter, HTTPException, Query
import httpx

router = APIRouter(prefix="/weather", tags=["Weather & Disease Risk"])

WEATHER_URL = "https://api.open-meteo.com/v1/forecast"

DISEASE_RULES = {
    "tomato": {
        "disease": "Early Blight",
        "temp_min": 20,
        "temp_max": 30,
        "humidity_min": 75,
    },
    "potato": {
        "disease": "Late Blight",
        "temp_min": 10,
        "temp_max": 22,
        "humidity_min": 85,
    },
    "wheat": {
        "disease": "Yellow Rust (Stripe Rust)",
        "temp_min": 7,
        "temp_max": 20,
        "humidity_min": 75,
    },
    "paddy": {
        "disease": "Rice Blast",
        "temp_min": 20,
        "temp_max": 32,
        "humidity_min": 80,
    },
    "rice": {
        "disease": "Rice Blast",
        "temp_min": 20,
        "temp_max": 32,
        "humidity_min": 80,
    },
    "maize": {
        "disease": "Northern Corn Leaf Blight",
        "temp_min": 18,
        "temp_max": 28,
        "humidity_min": 78,
    },
    "sugarcane": {
        "disease": "Red Rot",
        "temp_min": 24,
        "temp_max": 35,
        "humidity_min": 80,
    },
}


def compute_risk(rule: dict, temperature: float, humidity: float, rainfall: float) -> dict:
    score = 0
    reasons: list[str] = []

    if rule["temp_min"] <= temperature <= rule["temp_max"]:
        score += 30
        reasons.append(f"Temperature ({round(temperature, 1)}°C) is favourable for {rule['disease']}")

    if humidity >= rule["humidity_min"]:
        score += 40
        reasons.append(f"High humidity ({round(humidity, 1)}%) increases spore germination")

    if rainfall >= 2:
        score += 30
        reasons.append(f"Rainfall ({round(rainfall, 1)} mm) increases leaf wetness")

    if score >= 70:
        risk_level = "HIGH"
    elif score >= 40:
        risk_level = "MEDIUM"
    else:
        risk_level = "LOW"

    return {
        "risk_score": score,
        "risk_level": risk_level,
        "reasons": reasons,
    }


async def fetch_weather(latitude: float, longitude: float) -> dict:
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "current": [
            "temperature_2m",
            "relative_humidity_2m",
            "precipitation",
            "wind_speed_10m",
        ],
        "daily": [
            "temperature_2m_max",
            "temperature_2m_min",
            "precipitation_sum",
            "relative_humidity_2m_mean",
        ],
        "timezone": "auto",
        "forecast_days": 7,
    }
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.get(WEATHER_URL, params=params)
            response.raise_for_status()
            return response.json()
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Weather service unavailable")


@router.get("")
async def get_weather_route(
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
):
    data = await fetch_weather(latitude=latitude, longitude=longitude)
    return {
        "latitude": latitude,
        "longitude": longitude,
        "current_weather": data["current"],
        "forecast": data["daily"],
    }


@router.get("/predictions")
async def get_weather_predictions(
    crop: str = Query(..., description="Crop name: wheat, paddy, rice, maize, sugarcane, tomato, potato"),
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
):
    crop_key = crop.lower().strip()
    if crop_key not in DISEASE_RULES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported crop '{crop}'. Supported: {sorted(DISEASE_RULES.keys())}",
        )

    rule = DISEASE_RULES[crop_key]
    data = await fetch_weather(latitude=latitude, longitude=longitude)
    daily = data["daily"]

    outbreaks = []
    for index, date_str in enumerate(daily["time"]):
        temp_avg = (daily["temperature_2m_max"][index] + daily["temperature_2m_min"][index]) / 2
        humidity = daily["relative_humidity_2m_mean"][index]
        rainfall = daily["precipitation_sum"][index]
        risk = compute_risk(rule, temp_avg, humidity, rainfall)
        outbreaks.append(
            {
                "crop": crop_key,
                "disease": rule["disease"],
                "date": date_str,
                "temperature_avg_c": round(temp_avg, 1),
                "humidity_pct": humidity,
                "rainfall_mm": rainfall,
                **risk,
            }
        )
    return outbreaks


@router.get("/todayPrediction")
async def get_today_prediction(
    crop: str = Query(..., description="Crop name: wheat, paddy, rice, maize, sugarcane, tomato, potato"),
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
):
    crop_key = crop.lower().strip()
    if crop_key not in DISEASE_RULES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported crop '{crop}'. Supported: {sorted(DISEASE_RULES.keys())}",
        )

    rule = DISEASE_RULES[crop_key]
    data = await fetch_weather(latitude=latitude, longitude=longitude)
    current = data["current"]
    risk = compute_risk(
        rule,
        current["temperature_2m"],
        current["relative_humidity_2m"],
        current["precipitation"],
    )
    return {
        "crop": crop_key,
        "disease": rule["disease"],
        "temperature_c": current["temperature_2m"],
        "humidity_pct": current["relative_humidity_2m"],
        "rainfall_mm": current["precipitation"],
        **risk,
    }