import httpx
from fastapi import HTTPException

WEATHER_URL = "https://api.open-meteo.com/v1/forecast"

# Example rules for the MVP
DISEASE_RULES = {
    "tomato": {
        "disease": "Early Blight",
        "temp_min": 20,
        "temp_max": 30,
        "humidity_min": 75
    },

    "potato": {
        "disease": "Late Blight",
        "temp_min": 10,
        "temp_max": 22,
        "humidity_min": 85
    },

    "wheat": {
        "disease": "Yellow Rust",
        "temp_min": 7,
        "temp_max": 18,
        "humidity_min": 80
    }
}

async def get_weather(latitude: float, longitude: float):

    params = {
        "latitude": latitude,
        "longitude": longitude,

        "current": [
            "temperature_2m",
            "relative_humidity_2m",
            "precipitation",
            "wind_speed_10m"
        ],

        "daily": [
            "temperature_2m_max",
            "temperature_2m_min",
            "precipitation_sum",
            "relative_humidity_2m_mean"
        ],

        "timezone": "auto",
        "forecast_days": 7
    }



    try:
        async with httpx.AsyncClient(timeout=20.0) as client:

            response = await client.get(
                WEATHER_URL,
                params=params
            )

            response.raise_for_status()

            return response.json()

    except httpx.HTTPError:
        raise HTTPException(
            status_code=502,
            detail="Weather service unavailable"
        )


async def predict_outbreak(
    crop: str,
    latitude: float, longitude: float
):

    crop = crop.lower().strip()

    if crop not in DISEASE_RULES:
        raise ValueError("Unsupported crop")

    rule = DISEASE_RULES[crop]
    outbreaks = []
    data = await get_weather(latitude=latitude, longitude=longitude)

    for index, time in data['daily']['time']:
            
            temperature_max = data['daily']["temperature_2m_max"][index]
            temperature_min = data['daily']['temperature_2m_min'][index]
            humidity = data["daily"]["relative_humidity_2m_mean"][index]
            rainfall = data['daily']['precipitation_sum'][index]
            temperature = (temperature_max + temperature_min)/2

            score = 0
            reasons = []

            if rule["temp_min"] <= temperature <= rule["temp_max"]:

                score += 30
                reasons.append(
                    "Temperature is favourable"
                )

            if humidity >= rule["humidity_min"]:
                score += 40

                reasons.append(
                    "High humidity detected"
                )

            if rainfall >= 2:
                score += 30
                reasons.append(
                    "Rainfall may increase leaf wetness"
                )

            if score >= 70:
                risk = "HIGH"

            elif score >= 40:
                risk = "MEDIUM"

            else:
                risk = "LOW"

            score = 0
            reasons = []
            outbreaks.append({
                "crop": crop,
                "disease": rule["disease"],
                "risk_score": score,
                "risk_level": risk,
                "reasons": reasons,
                "date": time
            })

    return outbreaks

async def predict_outbreak_today(
    crop: str,
    lat: float,
    long: float
):

    crop = crop.lower().strip()

    if crop not in DISEASE_RULES:
        raise ValueError("Unsupported crop")

    rule = DISEASE_RULES[crop]
    data = await get_weather(longitude=long, latitude=lat)
    temperature = data['current']['temperature_2m']
    humidity = data['current']['relative_humidity_2m']
    rainfall = data['current']['precipitation']

    score = 0
    reasons = []

    # Temperature condition
    if rule["temp_min"] <= temperature <= rule["temp_max"]:

        score += 30

        reasons.append(
            "Temperature is favourable"
        )

    # Humidity condition
    if humidity >= rule["humidity_min"]:

        score += 40

        reasons.append(
            "High humidity detected"
        )

    # Rainfall condition
    if rainfall >= 2:

        score += 30

        reasons.append(
            "Rainfall may increase leaf wetness"
        )

    # Risk classification
    if score >= 70:
        risk = "HIGH"

    elif score >= 40:
        risk = "MEDIUM"

    else:
        risk = "LOW"

    return {
        "crop": crop,
        "disease": rule["disease"],
        "risk_score": score,
        "risk_level": risk,
        "reasons": reasons
    }