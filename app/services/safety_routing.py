"""Single source of truth for residue health safety routing."""

CLEAN_ONLY_OUTLETS: tuple[str, ...] = (
    "cattle_feed",
    "paper_mill",
    "packaging",
    "mushroom_substrate",
)

SAFE_CONTAMINATED_OUTLETS: tuple[str, ...] = (
    "compost",
    "biogas",
    "biomass_power",
)

ALL_OUTLETS: tuple[str, ...] = CLEAN_ONLY_OUTLETS + SAFE_CONTAMINATED_OUTLETS

# Average mandi/plant farmgate price hints (INR per kg) around Chandigarh/Punjab
BASE_PRICES_INR_PER_KG: dict[str, dict[str, float]] = {
    "paddy": {"clean": 2.4, "contaminated": 1.3},
    "rice": {"clean": 2.4, "contaminated": 1.3},
    "wheat": {"clean": 3.8, "contaminated": 1.6},
    "maize": {"clean": 2.2, "contaminated": 1.2},
    "sugarcane": {"clean": 1.9, "contaminated": 1.1},
    "tomato": {"clean": 1.1, "contaminated": 0.7},
    "potato": {"clean": 1.0, "contaminated": 0.6},
    "default": {"clean": 2.0, "contaminated": 1.1},
}


def normalize_health_status(status: str) -> str:
    value = (status or "").strip().lower()
    if value in {"clean", "healthy", "safe"}:
        return "clean"
    return "contaminated"


def normalize_buyer_type(buyer_type: str) -> str:
    value = (buyer_type or "").strip().lower().replace(" ", "_").replace("-", "_")
    aliases = {
        "cattlefeed": "cattle_feed",
        "dairy": "cattle_feed",
        "fodder": "cattle_feed",
        "compost_plant": "compost",
        "vermicompost": "compost",
        "cbg": "biogas",
        "biogas_plant": "biogas",
        "biomass": "biomass_power",
        "paper": "paper_mill",
        "mushroom": "mushroom_substrate",
    }
    return aliases.get(value, value)


def buyer_accepts_contaminated(buyer_type: str) -> bool:
    normalized = normalize_buyer_type(buyer_type)
    return normalized in SAFE_CONTAMINATED_OUTLETS


def determine_outlets(health_status: str) -> dict[str, list[str]]:
    """
    Strictly compute allowed and blocked residue outlets from health status.
    Contaminated residue is NEVER allowed to go to cattle_feed or other clean-only buyers.
    """
    normalized = normalize_health_status(health_status)
    if normalized == "clean":
        return {
            "allowed_outlets": list(ALL_OUTLETS),
            "blocked_outlets": [],
        }
    return {
        "allowed_outlets": list(SAFE_CONTAMINATED_OUTLETS),
        "blocked_outlets": list(CLEAN_ONLY_OUTLETS),
    }


def buyer_can_accept_residue(buyer_type: str, health_status: str) -> bool:
    normalized_buyer = normalize_buyer_type(buyer_type)
    normalized_health = normalize_health_status(health_status)
    if normalized_health == "clean":
        return normalized_buyer in ALL_OUTLETS
    return normalized_buyer in SAFE_CONTAMINATED_OUTLETS


def estimate_price_per_kg(crop_type: str, health_status: str) -> float:
    crop_key = (crop_type or "").strip().lower()
    health_key = normalize_health_status(health_status)
    pricing = BASE_PRICES_INR_PER_KG.get(crop_key, BASE_PRICES_INR_PER_KG["default"])
    return pricing[health_key]
