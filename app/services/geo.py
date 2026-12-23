"""Geospatial helpers: Haversine distance, outbreak clustering, and GeoJSON output."""

from collections import Counter
import math
from typing import Any, Iterable

EARTH_RADIUS_KM = 6371.0


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two GPS points in kilometers."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return round(EARTH_RADIUS_KM * c, 2)


def cluster_outbreaks(
    records: Iterable[dict[str, Any]],
    radius_km: float = 5.0,
) -> list[dict[str, Any]]:
    """
    Lightweight greedy radius-based spatial clustering for officer dashboard maps.
    Works identically on SQLite and PostgreSQL/PostGIS.
    """
    clusters: list[dict[str, Any]] = []

    for rec in records:
        lat = rec.get("latitude")
        lon = rec.get("longitude")
        if lat is None or lon is None:
            continue

        matched_cluster = None
        for cluster in clusters:
            dist = haversine_km(lat, lon, cluster["center_lat"], cluster["center_lon"])
            if dist <= radius_km:
                matched_cluster = cluster
                break

        if matched_cluster is None:
            clusters.append(
                {
                    "center_lat": lat,
                    "center_lon": lon,
                    "points": [rec],
                }
            )
        else:
            pts = matched_cluster["points"]
            pts.append(rec)
            # Recompute running centroid
            matched_cluster["center_lat"] = sum(p["latitude"] for p in pts) / len(pts)
            matched_cluster["center_lon"] = sum(p["longitude"] for p in pts) / len(pts)

    results: list[dict[str, Any]] = []
    for idx, cluster in enumerate(clusters, start=1):
        pts = cluster["points"]
        issue_counts = Counter(p.get("issue_name", "Unknown") for p in pts)
        crop_counts = Counter(p.get("crop_type", "unknown") for p in pts if p.get("crop_type"))
        villages = sorted({p.get("village") for p in pts if p.get("village")})
        invasive_count = sum(1 for p in pts if p.get("is_invasive"))
        contaminated_count = sum(1 for p in pts if p.get("health_status") == "contaminated")
        high_sev_count = sum(1 for p in pts if p.get("severity") in {"high", "critical"})

        count = len(pts)
        if invasive_count > 0 or high_sev_count >= 2 or count >= 5:
            spread_risk = "HIGH"
        elif contaminated_count >= 2 or count >= 3:
            spread_risk = "MEDIUM"
        else:
            spread_risk = "LOW"

        dominant_issue, dominant_issue_count = issue_counts.most_common(1)[0]
        dominant_crop = crop_counts.most_common(1)[0][0] if crop_counts else "unknown"

        results.append(
            {
                "cluster_id": f"cluster-{idx}",
                "center": {
                    "latitude": round(cluster["center_lat"], 5),
                    "longitude": round(cluster["center_lon"], 5),
                },
                "radius_km": radius_km,
                "case_count": count,
                "contaminated_count": contaminated_count,
                "invasive_count": invasive_count,
                "dominant_issue": dominant_issue,
                "dominant_issue_count": dominant_issue_count,
                "dominant_crop": dominant_crop,
                "villages": villages,
                "spread_risk": spread_risk,
            }
        )

    results.sort(key=lambda c: ({"HIGH": 3, "MEDIUM": 2, "LOW": 1}[c["spread_risk"]], c["case_count"]), reverse=True)
    return results


def build_geojson_feature_collection(features_data: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Convert diagnosis dicts with lat/lon into MapLibre-ready GeoJSON."""
    features: list[dict[str, Any]] = []
    for item in features_data:
        lat = item.get("latitude")
        lon = item.get("longitude")
        if lat is None or lon is None:
            continue
        props = {k: v for k, v in item.items() if k not in {"latitude", "longitude"}}
        features.append(
            {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [lon, lat],  # GeoJSON is [lng, lat]
                },
                "properties": props,
            }
        )
    return {
        "type": "FeatureCollection",
        "features": features,
    }
