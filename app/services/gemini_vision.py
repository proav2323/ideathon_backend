"""Gemini Vision AI diagnosis service with multilingual output (EN/HI/PA/DO) and demo fallback."""

import base64
import hashlib
import json
import logging
import mimetypes
from pathlib import Path
from typing import Any, Optional

import httpx

from app.config import get_settings
from app.services.safety_routing import determine_outlets, normalize_health_status

logger = logging.getLogger("cropcycle.gemini")

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

SUPPORTED_LANGUAGES = ("en", "hi", "pa", "do")

SYSTEM_PROMPT = """You are CropCycle AI, an expert agronomist and invasive plant specialist serving farmers in Chandigarh, Punjab, Haryana, and Jammu.
Analyze the uploaded crop leaf, stalk, or weed photo and return STRICT JSON (no markdown fences) matching this exact schema:
{
  "crop_type": "wheat | paddy | rice | maize | sugarcane | tomato | potato | weed | other",
  "diagnosis_type": "healthy | disease | invasive",
  "issue_name": "Short clear name, e.g. Yellow Rust, Rice Blast, Parthenium hysterophorus, or Healthy Crop",
  "diseases": ["list of detected diseases or invasive species; empty list if healthy"],
  "confidence": 0.0,
  "severity": "none | low | medium | high | critical",
  "is_invasive": false,
  "health_status": "clean | contaminated",
  "summary": {
    "en": "1-2 sentence plain-language diagnosis in English",
    "hi": "1-2 sentence plain-language diagnosis in Hindi (Devanagari)",
    "pa": "1-2 sentence plain-language diagnosis in Punjabi (Gurmukhi)",
    "do": "1-2 sentence plain-language diagnosis in Dogri (Devanagari)"
  },
  "treatment_steps": {
    "en": ["step 1", "step 2", "step 3"],
    "hi": ["step 1 in Hindi", "step 2", "step 3"],
    "pa": ["step 1 in Punjabi", "step 2", "step 3"],
    "do": ["step 1 in Dogri", "step 2", "step 3"]
  },
  "residue_advice": {
    "en": "Clear advice on whether leftover stalks can be sold to cattle-feed/clean buyers or MUST go to compost/biogas only",
    "hi": "Same residue advice in Hindi",
    "pa": "Same residue advice in Punjabi",
    "do": "Same residue advice in Dogri"
  }
}

Safety rules:
- If ANY crop disease (fungal/bacterial/viral) OR invasive weed species is detected, set health_status to "contaminated".
- Only set health_status to "clean" when the crop is genuinely healthy with no disease/invasive threat.
- Set confidence between 0.0 and 1.0.
- Keep advice practical, low-cost, and easy for smallholder farmers to follow. Do NOT recommend burning stubble.
"""


def _extract_json_object(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
        cleaned = cleaned.strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("No JSON object found in Gemini response.")
    return json.loads(cleaned[start : end + 1])


def _normalize_multilingual_dict(raw: Any, fallback_en: str) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if isinstance(raw, dict):
        en_val = raw.get("en") or fallback_en
        for lang in SUPPORTED_LANGUAGES:
            result[lang] = raw.get(lang) or en_val
    else:
        for lang in SUPPORTED_LANGUAGES:
            result[lang] = fallback_en
    return result


def _normalize_ai_result(raw: dict[str, Any], crop_hint: Optional[str], provider: str) -> dict[str, Any]:
    diagnosis_type = str(raw.get("diagnosis_type", "disease")).strip().lower()
    if diagnosis_type not in {"healthy", "disease", "invasive"}:
        diagnosis_type = "disease"

    is_invasive = bool(raw.get("is_invasive", False)) or diagnosis_type == "invasive"
    if diagnosis_type == "healthy" and not is_invasive:
        health_status = "clean"
    else:
        health_status = normalize_health_status(raw.get("health_status", "contaminated"))
        # Safety net: any disease or invasive detection forces contaminated
        if diagnosis_type in {"disease", "invasive"} or is_invasive:
            health_status = "contaminated"

    outlets = determine_outlets(health_status)
    crop_type = (raw.get("crop_type") or crop_hint or "wheat").strip().lower()
    issue_name = str(raw.get("issue_name") or ("Healthy Crop" if health_status == "clean" else "Unidentified Issue")).strip()
    diseases = raw.get("diseases") if isinstance(raw.get("diseases"), list) else ([] if health_status == "clean" else [issue_name])

    try:
        confidence = max(0.0, min(1.0, float(raw.get("confidence", 0.78))))
    except (TypeError, ValueError):
        confidence = 0.78

    severity = str(raw.get("severity", "none" if health_status == "clean" else "medium")).strip().lower()
    if severity not in {"none", "low", "medium", "high", "critical"}:
        severity = "medium"

    default_summary = (
        f"Your {crop_type} crop appears healthy and free of major disease."
        if health_status == "clean"
        else f"Detected {issue_name} in {crop_type}. Residue is marked contaminated for safety."
    )
    default_steps = (
        ["Continue routine monitoring.", "Harvest at optimal moisture.", "List clean residue to nearby buyers."]
        if health_status == "clean"
        else ["Isolate affected patch.", "Consult local agriculture officer.", "Route stalks only to compost or biogas."]
    )
    default_residue = (
        "Residue is SAFE for cattle feed, paper mills, packaging, compost, and biogas buyers."
        if health_status == "clean"
        else "BLOCKED from cattle feed. Route leftover stalks ONLY to compost, biogas, or biomass power plants."
    )

    return {
        "crop_type": crop_type,
        "diagnosis_type": diagnosis_type,
        "issue_name": issue_name,
        "diseases": diseases,
        "confidence": round(confidence, 3),
        "severity": severity,
        "is_invasive": is_invasive,
        "health_status": health_status,
        "allowed_outlets": outlets["allowed_outlets"],
        "blocked_outlets": outlets["blocked_outlets"],
        "summary": _normalize_multilingual_dict(raw.get("summary"), default_summary),
        "treatment_steps": _normalize_multilingual_dict(raw.get("treatment_steps"), default_steps),
        "residue_advice": _normalize_multilingual_dict(raw.get("residue_advice"), default_residue),
        "ai_provider": provider,
    }


def _demo_fallback_diagnosis(file_path: Path, filename: str, crop_hint: Optional[str]) -> dict[str, Any]:
    """
    Deterministic offline fallback used ONLY when GEMINI_API_KEY is not configured.
    Returns realistic multilingual output so the team can test the full pipeline immediately.
    """
    name_lower = (filename or "").lower()
    crop = (crop_hint or "").strip().lower()

    if any(k in name_lower for k in ("healthy", "clean", "fresh", "ok")):
        choice = "healthy"
    elif any(k in name_lower for k in ("weed", "invasive", "parthenium", "congress")):
        choice = "invasive"
    elif any(k in name_lower for k in ("rust", "blight", "blast", "sick", "disease", "fungus")):
        choice = "disease"
    else:
        digest = int(hashlib.md5(file_path.read_bytes()[:2048] or name_lower.encode()).hexdigest(), 16)
        choice = ("disease", "healthy", "invasive")[digest % 3]

    if choice == "healthy":
        return _normalize_ai_result(
            {
                "crop_type": crop or "paddy",
                "diagnosis_type": "healthy",
                "issue_name": "Healthy Crop",
                "diseases": [],
                "confidence": 0.91,
                "severity": "none",
                "is_invasive": False,
                "health_status": "clean",
                "summary": {
                    "en": f"Your {crop or 'paddy'} sample looks healthy with no visible disease or invasive weed.",
                    "hi": f"आपकी {crop or 'धान'} की फसल स्वस्थ दिख रही है, कोई बीमारी या आक्रामक खरपतवार नहीं दिखा।",
                    "pa": f"ਤੁਹਾਡੀ {crop or 'ਝੋਨੇ'} ਦੀ ਫ਼ਸਲ ਤੰਦਰੁਸਤ ਲੱਗ ਰਹੀ ਹੈ, ਕੋਈ ਬਿਮਾਰੀ ਜਾਂ ਨਦੀਨ ਨਹੀਂ ਮਿਲਿਆ।",
                    "do": f"तुहाड़ी {crop or 'धान'} दी फसल सेहतमंद दिक्खी दी ऐ, कोई बिमारी जां खतरनाक घास नेईं लब्भी।",
                },
                "treatment_steps": {
                    "en": [
                        "No chemical spray is required right now.",
                        "Keep checking leaf undersides after rain or high humidity.",
                        "Schedule harvest cleanly and sell stalks to verified nearby buyers.",
                    ],
                    "hi": [
                        "अभी किसी रासायनिक छिड़काव की आवश्यकता नहीं है।",
                        "बारिश या अधिक नमी के बाद पत्तियों की निचली सतह की जांच करते रहें।",
                        "कटाई के बाद पुआल को जलाएं नहीं, बल्कि नजदीकी खरीदारों को बेचें।",
                    ],
                    "pa": [
                        "ਇਸ ਵੇਲੇ ਕਿਸੇ ਰਸਾਇਣਕ ਸਪਰੇਅ ਦੀ ਲੋੜ ਨਹੀਂ ਹੈ।",
                        "ਮੀਂਹ ਜਾਂ ਵੱਧ ਨਮੀ ਤੋਂ ਬਾਅਦ ਪੱਤਿਆਂ ਦੇ ਹੇਠਲੇ ਹਿੱਸੇ ਦੀ ਜਾਂਚ ਕਰਦੇ ਰਹੋ।",
                        "ਵਾਢੀ ਤੋਂ ਬਾਅਦ ਪਰਾਲੀ ਨੂੰ ਨਾ ਸਾੜੋ, ਨੇੜਲੇ ਖਰੀਦਦਾਰਾਂ ਨੂੰ ਵੇਚੋ।",
                    ],
                    "do": [
                        "हुणें कुसै रासायनिक स्प्रे दी लोड़ नेईं ऐ।",
                        "बरखा जां ज्यादा नमी दे बाद पत्तें दी हेठली पासे दी जांच करदे रओ।",
                        "कटाई दे बाद पराली गी मत साड़ो, नेड़ले खरीदारें गी बेचो।",
                    ],
                },
                "residue_advice": {
                    "en": "CLEAN residue: safe to sell for cattle feed, paper mills, packaging, compost, or biogas.",
                    "hi": "स्वच्छ अवशेष: पशु चारे, पेपर मिल, पैकेजिंग, खाद या बायोगैस के लिए बेचना सुरक्षित है।",
                    "pa": "ਸਾਫ਼ ਰਹਿੰਦ-ਖੂੰਹਦ: ਪਸ਼ੂ ਚਾਰੇ, ਪੇਪਰ ਮਿੱਲ, ਪੈਕੇਜਿੰਗ, ਖਾਦ ਜਾਂ ਬਾਇਓਗੈਸ ਲਈ ਵੇਚਣਾ ਸੁਰੱਖਿਅਤ ਹੈ।",
                    "do": "साफ पराली: डंगरें दे चारे, पेपर मिल, पैकेजिंग, खाद जां बायोगैस आस्तै बेचना सुरक्षित ऐ।",
                },
            },
            crop_hint,
            provider="demo_fallback",
        )

    if choice == "invasive":
        return _normalize_ai_result(
            {
                "crop_type": crop or "weed",
                "diagnosis_type": "invasive",
                "issue_name": "Parthenium hysterophorus (Congress Grass)",
                "diseases": ["Parthenium hysterophorus"],
                "confidence": 0.87,
                "severity": "high",
                "is_invasive": True,
                "health_status": "contaminated",
                "summary": {
                    "en": "Invasive Parthenium (Congress grass) detected. It spreads rapidly and is toxic to cattle.",
                    "hi": "आक्रामक पार्थेनियम (गाजर घास / कांग्रेस घास) पाई गई है। यह तेजी से फैलती है और पशुओं के लिए हानिकारक है।",
                    "pa": "ਹਮਲਾਵਰ ਪਾਰਥੀਨੀਅਮ (ਕਾਂਗਰਸ ਘਾਹ) ਮਿਲਿਆ ਹੈ। ਇਹ ਤੇਜ਼ੀ ਨਾਲ ਫੈਲਦਾ ਹੈ ਅਤੇ ਪਸ਼ੂਆਂ ਲਈ ਜ਼ਹਿਰੀਲਾ ਹੈ।",
                    "do": "खतरनाक पार्थेनियम (कांग्रेस घास) लब्भी ऐ। एह तेज़ी कन्नै फैलदी ऐ ते डंगरें आस्तै ज़हरीली ऐ।",
                },
                "treatment_steps": {
                    "en": [
                        "Wear gloves and pull weeds before flowering to stop seed spread.",
                        "Bag removed biomass immediately; do not leave it near irrigation channels.",
                        "Notify your village agriculture officer so neighbouring farms can inspect borders.",
                    ],
                    "hi": [
                        "बीज फैलने से रोकने के लिए दस्ताने पहनकर फूल आने से पहले घास उखाड़ दें।",
                        "निकाली गई घास को तुरंत बोरे में भरें; सिंचाई नालियों के पास न छोड़ें।",
                        "अपने गांव के कृषि अधिकारी को सूचित करें ताकि आसपास के किसान जांच कर सकें।",
                    ],
                    "pa": [
                        "ਬੀਜ ਫੈਲਣ ਤੋਂ ਰੋਕਣ ਲਈ ਦਸਤਾਨੇ ਪਾ ਕੇ ਫੁੱਲ ਆਉਣ ਤੋਂ ਪਹਿਲਾਂ ਨਦੀਨ ਪੁੱਟ ਦਿਓ।",
                        "ਕੱਢੇ ਹੋਏ ਘਾਹ ਨੂੰ ਤੁਰੰਤ ਬੋਰੀ ਵਿੱਚ ਬੰਦ ਕਰੋ; ਖਾਲਾਂ ਦੇ ਕੋਲ ਨਾ ਛੱਡੋ।",
                        "ਆਪਣੇ ਪਿੰਡ ਦੇ ਖੇਤੀਬਾੜੀ ਅਫ਼ਸਰ ਨੂੰ ਸੂਚਿਤ ਕਰੋ ਤਾਂ ਜੋ ਗੁਆਂਢੀ ਕਿਸਾਨ ਵੀ ਜਾਂਚ ਕਰ ਸਕਣ।",
                    ],
                    "do": [
                        "बीज फैलने थमां रोकने आस्तै दस्ताने पा के फुल्ल औने थमां पैह्ले घास उखाड़ो।",
                        "कड्डी हुई घास गी फौरन बोरे च भरो; नाली दे नेड़े मत छोड़ो।",
                        "अपने ग्रां दे खेतीबाड़ी अफसर गी दस्सो तां जे पड़ोसी किसान बी जांच करी सकन।",
                    ],
                },
                "residue_advice": {
                    "en": "CONTAMINATED residue: BLOCKED from cattle feed. Route ONLY to closed compost or biogas plants.",
                    "hi": "संदूषित अवशेष: पशु चारे के लिए प्रतिबंधित। इसे केवल खाद (कम्पोस्ट) या बायोगैस संयंत्र में भेजें।",
                    "pa": "ਦੂਸ਼ਿਤ ਰਹਿੰਦ-ਖੂੰਹਦ: ਪਸ਼ੂ ਚਾਰੇ ਲਈ ਬੰਦ ਹੈ। ਸਿਰਫ਼ ਕੰਪੋਸਟ ਜਾਂ ਬਾਇਓਗੈਸ ਪਲਾਂਟ ਵਿੱਚ ਭੇਜੋ।",
                    "do": "दूषित पराली: डंगरें दे चारे आस्तै बंद ऐ। सिर्फ कंपोस्ट जां बायोगैस प्लांट च भेजो।",
                },
            },
            crop_hint,
            provider="demo_fallback",
        )

    return _normalize_ai_result(
        {
            "crop_type": crop or "wheat",
            "diagnosis_type": "disease",
            "issue_name": "Yellow Rust (Stripe Rust)" if (crop or "wheat") == "wheat" else "Fungal Leaf Blight",
            "diseases": ["Yellow Rust" if (crop or "wheat") == "wheat" else "Fungal Leaf Blight"],
            "confidence": 0.86,
            "severity": "medium",
            "is_invasive": False,
            "health_status": "contaminated",
            "summary": {
                "en": f"Likely fungal infection detected on {crop or 'wheat'} leaves with moderate spread risk in cool humid weather.",
                "hi": f"{crop or 'गेहूं'} की पत्तियों पर फफूंद रोग के लक्षण हैं; ठंडे और नमी वाले मौसम में फैलने का खतरा है।",
                "pa": f"{crop or 'ਕਣਕ'} ਦੇ ਪੱਤਿਆਂ ਉੱਤੇ ਉੱਲੀ ਰੋਗ ਦੇ ਲੱਛਣ ਹਨ; ਠੰਢੇ ਅਤੇ ਨਮੀ ਵਾਲੇ ਮੌਸਮ ਵਿੱਚ ਫੈਲਣ ਦਾ ਖ਼ਤਰਾ ਹੈ।",
                "do": f"{crop or 'कणक'} दे पत्तें पर फफूंदी बिमारी दे लक्षण न; ठंडे ते नमी वाले मौसम च फैलने दा खतरा ऐ।",
            },
            "treatment_steps": {
                "en": [
                    "Inspect nearby rows and mark the affected patch.",
                    "Consult your local Krishi Vigyan Kendra / officer before applying recommended fungicide.",
                    "Avoid overhead irrigation late in the evening to reduce leaf wetness.",
                ],
                "hi": [
                    "पास की कतारों की जांच करें और प्रभावित हिस्से को चिह्नित करें।",
                    "फफूंदनाशक छिड़काव से पहले स्थानीय कृषि विज्ञान केंद्र या अधिकारी से सलाह लें।",
                    "पत्तियों पर नमी कम करने के लिए देर शाम को फव्वारा सिंचाई से बचें।",
                ],
                "pa": [
                    "ਨੇੜਲੀਆਂ ਕਤਾਰਾਂ ਦੀ ਜਾਂਚ ਕਰੋ ਅਤੇ ਪ੍ਰਭਾਵਿਤ ਹਿੱਸੇ ਦੀ ਨਿਸ਼ਾਨਦੇਹੀ ਕਰੋ।",
                    "ਉੱਲੀਨਾਸ਼ਕ ਵਰਤਣ ਤੋਂ ਪਹਿਲਾਂ ਖੇਤੀਬਾੜੀ ਅਫ਼ਸਰ ਜਾਂ ਕੇ.ਵੀ.ਕੇ. ਨਾਲ ਸਲਾਹ ਕਰੋ।",
                    "ਪੱਤਿਆਂ ਦੀ ਨਮੀ ਘਟਾਉਣ ਲਈ ਸ਼ਾਮ ਨੂੰ ਉੱਪਰੋਂ ਸਿੰਚਾਈ ਨਾ ਕਰੋ।",
                ],
                "do": [
                    "नेड़ली कतारें दी जांच करो ते प्रभावित थाहर गी चिह्नित करो।",
                    "दवाई छिड़कने थमां पैह्ले स्थानीय खेतीबाड़ी अफसर कन्नै सलाह करो।",
                    "पत्तें पर नमी घटाने आस्तै शाम गी फव्वारा सिंचाई मत करो।",
                ],
            },
            "residue_advice": {
                "en": "CONTAMINATED residue: NEVER sell as cattle feed. Route stalks ONLY to compost, biogas, or biomass power.",
                "hi": "संदूषित अवशेष: इसे पशु चारे के रूप में कभी न बेचें। केवल खाद, बायोगैस या बायोमास प्लांट को दें।",
                "pa": "ਦੂਸ਼ਿਤ ਰਹਿੰਦ-ਖੂੰਹਦ: ਪਸ਼ੂ ਚਾਰੇ ਵਜੋਂ ਕਦੇ ਨਾ ਵੇਚੋ। ਸਿਰਫ਼ ਕੰਪੋਸਟ, ਬਾਇਓਗੈਸ ਜਾਂ ਬਾਇਓਮਾਸ ਪਲਾਂਟ ਨੂੰ ਦਿਓ।",
                "do": "दूषित पराली: डंगरें दे चारे आस्तै कदें मत बेचो। सिर्फ कंपोस्ट, बायोगैस जां बायोमास प्लांट गी देओ।",
            },
        },
        crop_hint,
        provider="demo_fallback",
    )


async def analyze_crop_image(
    file_path: Path,
    filename: str,
    crop_hint: Optional[str] = None,
    preferred_language: str = "en",
) -> dict[str, Any]:
    """
    Analyze a crop or weed photo using Gemini Vision REST API.
    Falls back cleanly to demo_fallback if GEMINI_API_KEY is unset or call fails.
    """
    settings = get_settings()
    if not settings.gemini_api_key:
        logger.info("GEMINI_API_KEY not configured; using demo_fallback diagnosis.")
        return _demo_fallback_diagnosis(file_path, filename, crop_hint)

    mime_type, _ = mimetypes.guess_type(str(file_path))
    if not mime_type or not mime_type.startswith("image/"):
        mime_type = "image/jpeg"

    image_b64 = base64.b64encode(file_path.read_bytes()).decode("utf-8")
    user_prompt = "Analyze this agricultural photo and return the JSON response."
    if crop_hint:
        user_prompt += f" The farmer thinks the crop is: {crop_hint}."
    if preferred_language in SUPPORTED_LANGUAGES:
        user_prompt += f" Ensure high quality translation especially for language code '{preferred_language}'."

    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [
            {
                "parts": [
                    {"text": user_prompt},
                    {"inline_data": {"mime_type": mime_type, "data": image_b64}},
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }

    url = f"{GEMINI_API_BASE}/{settings.gemini_model}:generateContent"

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                url,
                params={"key": settings.gemini_api_key},
                json=payload,
            )
            response.raise_for_status()
            data = response.json()

        text = data["candidates"][0]["content"]["parts"][0]["text"]
        parsed = _extract_json_object(text)
        return _normalize_ai_result(parsed, crop_hint, provider="gemini")
    except Exception as exc:
        logger.warning("Gemini Vision call failed (%s); falling back to demo_fallback.", exc)
        fallback = _demo_fallback_diagnosis(file_path, filename, crop_hint)
        fallback["ai_provider"] = "demo_fallback_after_error"
        return fallback
