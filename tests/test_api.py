import datetime as dt
import io
import os
import tempfile

# Configure isolated test environment BEFORE importing app modules
_tmp_dir = tempfile.mkdtemp(prefix="cropcycle_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_dir}/test.db"
os.environ["UPLOAD_DIR"] = os.path.join(_tmp_dir, "uploads")
os.environ["DEV_AUTH_BYPASS"] = "true"
os.environ["GEMINI_API_KEY"] = ""

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app.api.weather import DISEASE_RULES, compute_risk  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import seed  # noqa: E402

client = TestClient(app)


def _make_test_png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=(80, 140, 60)).save(buf, format="PNG")
    return buf.getvalue()


def test_health_and_seed():
    seed()
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "healthy"
    assert body["database"] == "sqlite"
    assert body["dev_auth_bypass"] is True


def test_auth_dev_bypass_flow():
    token = "dev:+919999000111"

    # Not yet signed up
    v1 = client.post("/users/verify", json={"token": token})
    assert v1.status_code == 200
    assert v1.json()["signed_in"] is False

    # Sign up
    su = client.post(
        "/users/signUp",
        json={
            "name": "Test Farmer",
            "role": "farmer",
            "language": "pa",
            "village": "Dhanas",
            "id_token": token,
        },
    )
    assert su.status_code == 201, su.text
    user_id = su.json()["id"]
    assert user_id != token  # Must NOT store raw token as PK

    # Duplicate sign up rejected with 409
    dup = client.post(
        "/users/signUp",
        json={
            "name": "Test Farmer",
            "role": "farmer",
            "language": "pa",
            "id_token": token,
        },
    )
    assert dup.status_code == 409

    # Get profile
    me = client.get("/users", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["phone"] == "+919999000111"

    # Create farm & list
    farm = client.post(
        "/farms/add",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": "North Plot",
            "village": "Dhanas",
            "crop_type": "wheat",
            "crop_stage": "flowering",
            "area": 3.5,
            "latitude": 30.765,
            "longitude": 76.744,
        },
    )
    assert farm.status_code == 201, farm.text
    farms_list = client.get("/farms/", headers={"Authorization": f"Bearer {token}"})
    assert farms_list.status_code == 200
    assert len(farms_list.json()) == 1


def test_diagnosis_upload_and_safety_routing_blocks_cattle_feed():
    seed()

    # Upload a diseased leaf image on a farm
    img_bytes = _make_test_png()
    diag_res = client.post(
        "/diagnosis/upload",
        data={
            "farm_id": "farm-dhanas-1",
            "crop_type": "wheat",
            "language": "pa",
        },
        files={"file": ("wheat_yellow_rust.png", img_bytes, "image/png")},
    )
    assert diag_res.status_code == 201, diag_res.text
    diag = diag_res.json()
    assert diag["health_status"] == "contaminated"
    assert "cattle_feed" in diag["blocked_outlets"]
    assert "compost" in diag["allowed_outlets"]
    assert "biogas" in diag["allowed_outlets"]
    for lang in ("en", "hi", "pa", "do"):
        assert lang in diag["summary"]
        assert lang in diag["treatment_steps"]
        assert lang in diag["residue_advice"]

    # Attempt to sneak a contaminated farm's residue in as "clean" with cattle_feed requested
    residue_res = client.post(
        "/residues/create",
        json={
            "farm_id": "farm-dhanas-1",
            "diagnosis_id": diag["id"],
            "crop_type": "wheat",
            "quantity_kg": 1000,
            "health_status": "clean",
            "availability_date": (dt.date.today() + dt.timedelta(days=2)).isoformat(),
            "requested_outlets": ["cattle_feed", "compost"],
        },
    )
    assert residue_res.status_code == 201, residue_res.text
    res_body = residue_res.json()
    assert res_body["health_status"] == "contaminated"
    assert "cattle_feed" not in res_body["allowed_outlets"]
    assert "cattle_feed" in res_body["blocked_outlets"]
    assert res_body["safety_note"] is not None

    # Match buyers: NO cattle_feed buyer should appear!
    matches_res = client.get(f"/residues/{res_body['id']}/matches")
    assert matches_res.status_code == 200
    matches_body = matches_res.json()
    assert matches_body["matches_count"] >= 1
    assert matches_body["blocked_buyers_for_safety"] >= 1
    for buyer in matches_body["matches"]:
        assert buyer["buyer_type"] not in {"cattle_feed", "paper_mill", "packaging", "mushroom_substrate"}
        assert buyer["accepts_contaminated"] is True

    # Direct booking to a cattle_feed buyer MUST be rejected with 400
    bad_booking = client.post(
        f"/residues/{res_body['id']}/request",
        json={"buyer_id": "buyer-cattle-1"},
    )
    assert bad_booking.status_code == 400
    assert "SAFETY BLOCK" in bad_booking.json()["detail"]

    # Booking to a compost plant MUST succeed
    good_booking = client.post(
        f"/residues/{res_body['id']}/request",
        json={"buyer_id": "buyer-compost-1", "notes": "Ready for pickup Tuesday"},
    )
    assert good_booking.status_code == 201
    assert good_booking.json()["buyer_type"] == "compost"


def test_clean_residue_matches_cattle_feed_and_nearby_sorted():
    seed()
    matches_res = client.get("/residues/res-hallomajra-clean/matches")
    assert matches_res.status_code == 200
    body = matches_res.json()
    assert body["health_status"] == "clean"
    buyer_types = {b["buyer_type"] for b in body["matches"]}
    assert "cattle_feed" in buyer_types
    distances = [b["distance_km"] for b in body["matches"]]
    assert distances == sorted(distances)


def test_officer_outbreaks_clusters_stats_and_advisories():
    seed()

    # GeoJSON FeatureCollection for MapLibre
    geo_res = client.get("/officer/outbreaks")
    assert geo_res.status_code == 200
    fc = geo_res.json()
    assert fc["type"] == "FeatureCollection"
    assert len(fc["features"]) >= 5
    first_coords = fc["features"][0]["geometry"]["coordinates"]
    # GeoJSON order is [lon, lat] around Chandigarh
    assert 76.0 < first_coords[0] < 77.5
    assert 30.0 < first_coords[1] < 31.5

    # Outbreak clusters: Dhanas & Khuda Lahora Yellow Rust cases should cluster together
    cl_res = client.get("/officer/clusters?radius_km=5")
    assert cl_res.status_code == 200
    clusters = cl_res.json()["clusters"]
    assert len(clusters) >= 1
    assert any(c["dominant_issue"].startswith("Yellow Rust") and c["case_count"] >= 2 for c in clusters)

    # Stats
    stats_res = client.get("/officer/stats")
    assert stats_res.status_code == 200
    stats = stats_res.json()
    assert stats["total_scans"] >= 5
    assert stats["invasive_alerts"] >= 1
    assert stats["residue_kg_routed"]["total_kg"] > 0

    # Create advisory & query nearby farmer advisories
    adv_create = client.post(
        "/officer/advisories",
        json={
            "title": "Parthenium Containment Advisory",
            "issue_name": "Parthenium hysterophorus",
            "crop_type": "weed",
            "severity": "critical",
            "village": "Maloya",
            "radius_km": 6,
            "latitude": 30.7356,
            "longitude": 76.7279,
            "message": "Inspect field bunds around Maloya immediately.",
        },
    )
    assert adv_create.status_code == 201
    nearby_adv = client.get("/advisories?latitude=30.736&longitude=76.728&radius_km=5")
    assert nearby_adv.status_code == 200
    assert len(nearby_adv.json()) >= 1


def test_weather_risk_calculation_bug_fixed():
    risk = compute_risk(DISEASE_RULES["wheat"], temperature=14.0, humidity=85.0, rainfall=3.5)
    assert risk["risk_score"] == 100
    assert risk["risk_level"] == "HIGH"
    assert len(risk["reasons"]) == 3

    paddy_risk = compute_risk(DISEASE_RULES["paddy"], temperature=26.0, humidity=84.0, rainfall=0.0)
    assert paddy_risk["risk_score"] == 70
    assert paddy_risk["risk_level"] == "HIGH"
