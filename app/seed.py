"""Idempotent seed script with realistic Chandigarh/Punjab demo data for CropCycle AI."""

import datetime as dt

from app.database import database, database_models
from app.database.database_models import Advisories, Buyers, Diagnosis, Farms, Residues, Users
from app.services.safety_routing import (
    buyer_accepts_contaminated,
    determine_outlets,
    estimate_price_per_kg,
)


def seed() -> None:
    database_models.Base.metadata.create_all(bind=database.engine)
    db = database.SessionLocal()
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    today = dt.date.today()

    try:
        # 1. Users (farmers, buyers, officer)
        users_data = [
            Users(id="user-farmer-1", name="Gurpreet Singh", phone="+919876500001", role="farmer", language="pa", village="Dhanas", created_at=now),
            Users(id="user-farmer-2", name="Harjit Kaur", phone="+919876500002", role="farmer", language="pa", village="Khuda Lahora", created_at=now),
            Users(id="user-farmer-3", name="Rajesh Kumar", phone="+919876500003", role="farmer", language="hi", village="Behlana", created_at=now),
            Users(id="user-farmer-4", name="Suresh Dogra", phone="+919876500004", role="farmer", language="do", village="Maloya", created_at=now),
            Users(id="user-officer-1", name="Dr. Simran Gill", phone="+919876500099", role="officer", language="en", village="Chandigarh HQ", created_at=now),
        ]
        for u in users_data:
            if not db.get(Users, u.id):
                db.add(u)
        db.flush()

        # 2. Farms around Chandigarh villages
        farms_data = [
            Farms(id="farm-dhanas-1", user_id="user-farmer-1", name="Dhanas North Plot", village="Dhanas", crop_type="wheat", crop_stage="flowering", area=4.5, latitude=30.7642, longitude=76.7438, created_at=now),
            Farms(id="farm-khuda-1", user_id="user-farmer-2", name="Khuda Lahora East", village="Khuda Lahora", crop_type="wheat", crop_stage="flowering", area=3.2, latitude=30.7785, longitude=76.7621, created_at=now),
            Farms(id="farm-behlana-1", user_id="user-farmer-3", name="Behlana Canal Field", village="Behlana", crop_type="paddy", crop_stage="harvest", area=6.0, latitude=30.6845, longitude=76.8091, created_at=now),
            Farms(id="farm-maloya-1", user_id="user-farmer-4", name="Maloya Border Plot", village="Maloya", crop_type="paddy", crop_stage="vegetative", area=2.8, latitude=30.7356, longitude=76.7279, created_at=now),
            Farms(id="farm-raipur-1", user_id="user-farmer-3", name="Raipur Kalan South", village="Raipur Kalan", crop_type="maize", crop_stage="harvest", area=3.8, latitude=30.6922, longitude=76.8355, created_at=now),
            Farms(id="farm-hallomajra-1", user_id="user-farmer-1", name="Hallo Majra West", village="Hallo Majra", crop_type="wheat", crop_stage="harvest", area=5.0, latitude=30.6948, longitude=76.7875, created_at=now),
        ]
        for f in farms_data:
            if not db.get(Farms, f.id):
                db.add(f)
        db.flush()

        # 3. Buyers (mix of clean-only and contaminated-safe plants)
        buyers_raw = [
            ("buyer-cattle-1", "Chandigarh Dairy Fodder Co-op", "+919815000101", "cattle_feed", "wheat", 20000, 3.9, "Sector 25 Milk Colony, Chandigarh", 30.7429, 76.7495),
            ("buyer-cattle-2", "Shivalik Pashu Ahaar Kendra", "+919815000102", "cattle_feed", "any", 15000, 3.2, "Dera Bassi Road, Mohali", 30.6480, 76.8210),
            ("buyer-paper-1", "Tricity Agro Paper & Pulp", "+919815000103", "paper_mill", "paddy", 30000, 2.5, "Industrial Area Phase II, Chandigarh", 30.6995, 76.7862),
            ("buyer-pack-1", "GreenMold Eco Packaging", "+919815000104", "packaging", "paddy", 12000, 2.7, "Zirakpur Industrial Belt", 30.6531, 76.8178),
            ("buyer-compost-1", "Dhanas Organic Compost Hub", "+919815000105", "compost", "any", 25000, 1.5, "Dhanas Waste-to-Compost Yard, Chandigarh", 30.7689, 76.7380),
            ("buyer-biogas-1", "PunjabBio CBG Biogas Plant", "+919815000106", "biogas", "any", 50000, 1.8, "Kharar-Landran Road, Mohali", 30.7312, 76.6780),
            ("buyer-biomass-1", "Panchkula Green Biomass Power", "+919815000107", "biomass_power", "any", 40000, 1.6, "Barwala Road, Panchkula", 30.6780, 76.9050),
        ]
        for bid, name, phone, btype, rcrop, qty, price, addr, lat, lon in buyers_raw:
            if not db.get(Buyers, bid):
                db.add(
                    Buyers(
                        id=bid,
                        user_id=None,
                        name=name,
                        phone=phone,
                        buyer_type=btype,
                        required_crop=rcrop,
                        required_quantity_kg=qty,
                        price_per_kg=price,
                        accepts_contaminated=buyer_accepts_contaminated(btype),
                        address=addr,
                        latitude=lat,
                        longitude=lon,
                        verified=True,
                        created_at=now,
                    )
                )

        # 4. Diagnosis records forming realistic outbreak clusters + clean farms
        clean_out = determine_outlets("clean")
        cont_out = determine_outlets("contaminated")

        diagnoses_data = [
            Diagnosis(
                id="diag-rust-1", farm_id="farm-dhanas-1", user_id="user-farmer-1",
                image_url="/uploads/demo-yellow-rust.jpg", crop_type="wheat",
                diagnosis_type="disease", issue_name="Yellow Rust (Stripe Rust)",
                diseases=["Yellow Rust"], confidence=0.91, severity="high",
                health_status="contaminated", is_invasive=False,
                allowed_outlets=cont_out["allowed_outlets"], blocked_outlets=cont_out["blocked_outlets"],
                summary={"en": "Yellow stripes detected on wheat leaves indicating Stripe Rust.", "hi": "गेहूं की पत्तियों पर पीली धारियां — पीला रतुआ के लक्षण।", "pa": "ਕਣਕ ਦੇ ਪੱਤਿਆਂ ਉੱਤੇ ਪੀਲੀਆਂ ਧਾਰੀਆਂ — ਪੀਲੀ ਕੁੰਗੀ।", "do": "कणक दे पत्तें पर पीली लकीरां — पीला रतुआ।"},
                treatment_steps={"en": ["Monitor neighbouring rows immediately.", "Apply recommended fungicide per PAU advisory.", "Route stalks to compost or biogas only."], "hi": ["पास की कतारों की तुरंत जांच करें।", "कृषि विभाग की सलाह से फफूंदनाशक छिड़कें।", "पुआल को केवल खाद या बायोगैस में भेजें।"], "pa": ["ਨੇੜਲੀਆਂ ਕਤਾਰਾਂ ਦੀ ਤੁਰੰਤ ਜਾਂਚ ਕਰੋ।", "ਪੀ.ਏ.ਯੂ. ਦੀ ਸਲਾਹ ਨਾਲ ਉੱਲੀਨਾਸ਼ਕ ਵਰਤੋ।", "ਪਰਾਲੀ ਸਿਰਫ਼ ਕੰਪੋਸਟ ਜਾਂ ਬਾਇਓਗੈਸ ਵਿੱਚ ਭੇਜੋ।"], "do": ["नेड़ली कतारें दी फौरन जांच करो।", "अफसर दी सलाह कन्नै दवाई छिड़को।", "पराली सिर्फ कंपोस्ट जां बायोगैस च भेजो।"]},
                residue_advice={"en": "BLOCKED from cattle feed. Route ONLY to compost, biogas, or biomass plants.", "hi": "पशु चारे के लिए प्रतिबंधित। केवल खाद या बायोगैस।", "pa": "ਪਸ਼ੂ ਚਾਰੇ ਲਈ ਬੰਦ। ਸਿਰਫ਼ ਕੰਪੋਸਟ ਜਾਂ ਬਾਇਓਗੈਸ।", "do": "डंगरें दे चारे आस्तै बंद। सिर्फ कंपोस्ट जां बायोगैस।"},
                latitude=30.7642, longitude=76.7438, village="Dhanas", ai_provider="demo_fallback",
                created_at=now - dt.timedelta(days=1), updated_at=now - dt.timedelta(days=1),
            ),
            Diagnosis(
                id="diag-rust-2", farm_id="farm-khuda-1", user_id="user-farmer-2",
                image_url="/uploads/demo-yellow-rust-2.jpg", crop_type="wheat",
                diagnosis_type="disease", issue_name="Yellow Rust (Stripe Rust)",
                diseases=["Yellow Rust"], confidence=0.88, severity="high",
                health_status="contaminated", is_invasive=False,
                allowed_outlets=cont_out["allowed_outlets"], blocked_outlets=cont_out["blocked_outlets"],
                summary={"en": "Confirmed stripe rust pustules spreading on flag leaf.", "hi": "गेहूं की ऊपरी पत्ती पर पीला रतुआ फैल रहा है।", "pa": "ਕਣਕ ਦੇ ਉੱਪਰਲੇ ਪੱਤੇ ਉੱਤੇ ਪੀਲੀ ਕੁੰਗੀ ਫੈਲ ਰਹੀ ਹੈ।", "do": "कणक दे उप्परले पत्ते पर पीला रतुआ फैली दा ऐ।"},
                treatment_steps={"en": ["Report to officer.", "Spray recommended propiconazole.", "Do not burn or feed stalks to cattle."], "hi": ["अधिकारी को रिपोर्ट करें।", "सही दवाई का छिड़काव करें।", "पुआल न जलाएं और न पशुओं को खिलाएं।"], "pa": ["ਅਫ਼ਸਰ ਨੂੰ ਰਿਪੋਰਟ ਕਰੋ।", "ਸਿਫਾਰਸ਼ ਕੀਤੀ ਦਵਾਈ ਛਿੜਕੋ।", "ਪਰਾਲੀ ਨਾ ਸਾੜੋ ਤੇ ਨਾ ਪਸ਼ੂਆਂ ਨੂੰ ਪਾਓ।"], "do": ["अफसर गी दस्सो।", "दस्सी हुई दवाई छिड़को।", "पराली मत साड़ो ते डंगरें गी मत पाओ।"]},
                residue_advice={"en": "Route ONLY to compost or biogas plants.", "hi": "केवल खाद या बायोगैस प्लांट में भेजें।", "pa": "ਸਿਰਫ਼ ਕੰਪੋਸਟ ਜਾਂ ਬਾਇਓਗੈਸ ਪਲਾਂਟ ਵਿੱਚ ਭੇਜੋ।", "do": "सिर्फ कंपोस्ट जां बायोगैस प्लांट च भेजो।"},
                latitude=30.7785, longitude=76.7621, village="Khuda Lahora", ai_provider="demo_fallback",
                created_at=now - dt.timedelta(days=2), updated_at=now - dt.timedelta(days=2),
            ),
            Diagnosis(
                id="diag-invasive-1", farm_id="farm-maloya-1", user_id="user-farmer-4",
                image_url="/uploads/demo-parthenium.jpg", crop_type="weed",
                diagnosis_type="invasive", issue_name="Parthenium hysterophorus (Congress Grass)",
                diseases=["Parthenium hysterophorus"], confidence=0.93, severity="critical",
                health_status="contaminated", is_invasive=True,
                allowed_outlets=cont_out["allowed_outlets"], blocked_outlets=cont_out["blocked_outlets"],
                summary={"en": "Invasive Congress grass detected along field bunds.", "hi": "खेत की मेड़ पर आक्रामक कांग्रेस घास पाई गई।", "pa": "ਖੇਤ ਦੀ ਵੱਟ ਉੱਤੇ ਹਮਲਾਵਰ ਕਾਂਗਰਸ ਘਾਹ ਮਿਲਿਆ।", "do": "खेत दी मेड़ पर खतरनाक कांग्रेस घास लब्भी।"},
                treatment_steps={"en": ["Pull out with gloves before seeding.", "Dispose into closed biogas/compost unit.", "Warn adjacent farmers."], "hi": ["दस्ताने पहनकर बीज आने से पहले उखाड़ें।", "बंद बायोगैस/कम्पोस्ट इकाई में डालें।", "पड़ोसी किसानों को सतर्क करें।"], "pa": ["ਦਸਤਾਨੇ ਪਾ ਕੇ ਬੀਜ ਬਣਨ ਤੋਂ ਪਹਿਲਾਂ ਪੁੱਟ ਦਿਓ।", "ਬਾਇਓਗੈਸ/ਕੰਪੋਸਟ ਵਿੱਚ ਭੇਜੋ।", "ਗੁਆਂਢੀ ਕਿਸਾਨਾਂ ਨੂੰ ਸੁਚੇਤ ਕਰੋ।"], "do": ["दस्ताने पा के बीज बनने थमां पैह्ले उखाड़ो।", "बायोगैस/कंपोस्ट च पाओ।", "पड़ोसी किसानें गी चेताओ।"]},
                residue_advice={"en": "TOXIC to cattle. BLOCKED from cattle feed; compost/biogas only.", "hi": "पशुओं के लिए जहरीली। केवल खाद या बायोगैस।", "pa": "ਪਸ਼ੂਆਂ ਲਈ ਜ਼ਹਿਰੀਲਾ। ਸਿਰਫ਼ ਕੰਪੋਸਟ/ਬਾਇਓਗੈਸ।", "do": "डंगरें आस्तै ज़हरीली। सिर्फ कंपोस्ट/बायोगैस।"},
                latitude=30.7356, longitude=76.7279, village="Maloya", ai_provider="demo_fallback",
                created_at=now - dt.timedelta(days=1), updated_at=now - dt.timedelta(days=1),
            ),
            Diagnosis(
                id="diag-clean-1", farm_id="farm-behlana-1", user_id="user-farmer-3",
                image_url="/uploads/demo-healthy-paddy.jpg", crop_type="paddy",
                diagnosis_type="healthy", issue_name="Healthy Crop",
                diseases=[], confidence=0.95, severity="none",
                health_status="clean", is_invasive=False,
                allowed_outlets=clean_out["allowed_outlets"], blocked_outlets=clean_out["blocked_outlets"],
                summary={"en": "Healthy paddy crop ready for clean residue marketplace.", "hi": "स्वस्थ धान फसल — स्वच्छ अवशेष बेचने के लिए तैयार।", "pa": "ਤੰਦਰੁਸਤ ਝੋਨੇ ਦੀ ਫ਼ਸਲ — ਸਾਫ਼ ਪਰਾਲੀ ਵੇਚਣ ਲਈ ਤਿਆਰ।", "do": "सेहतमंद धान दी फसल — साफ पराली बेचने आस्तै तैयार।"},
                treatment_steps={"en": ["Proceed with harvest.", "Sell stalks to paper mill, packaging, or cattle-feed buyers."], "hi": ["कटाई करें।", "पुआल पेपर मिल, पैकेजिंग या पशु चारा खरीदारों को बेचें।"], "pa": ["ਵਾਢੀ ਕਰੋ।", "ਪਰਾਲੀ ਪੇਪਰ ਮਿੱਲ, ਪੈਕੇਜਿੰਗ ਜਾਂ ਪਸ਼ੂ ਚਾਰੇ ਲਈ ਵੇਚੋ।"], "do": ["कटाई करो।", "पराली पेपर मिल, पैकेजिंग जां चारा खरीदारें गी बेचो।"]},
                residue_advice={"en": "CLEAN residue: safe for all buyers including cattle feed.", "hi": "स्वच्छ अवशेष: सभी खरीदारों के लिए सुरक्षित।", "pa": "ਸਾਫ਼ ਪਰਾਲੀ: ਸਾਰੇ ਖਰੀਦਦਾਰਾਂ ਲਈ ਸੁਰੱਖਿਅਤ।", "do": "साफ पराली: सारें खरीदारें आस्तै सुरक्षित।"},
                latitude=30.6845, longitude=76.8091, village="Behlana", ai_provider="demo_fallback",
                created_at=now - dt.timedelta(days=3), updated_at=now - dt.timedelta(days=3),
            ),
            Diagnosis(
                id="diag-clean-2", farm_id="farm-hallomajra-1", user_id="user-farmer-1",
                image_url="/uploads/demo-healthy-wheat.jpg", crop_type="wheat",
                diagnosis_type="healthy", issue_name="Healthy Crop",
                diseases=[], confidence=0.92, severity="none",
                health_status="clean", is_invasive=False,
                allowed_outlets=clean_out["allowed_outlets"], blocked_outlets=clean_out["blocked_outlets"],
                summary={"en": "Clean wheat straw eligible for dairy & cattle feed buyers.", "hi": "स्वच्छ गेहूं का भूसा — डेयरी व चारे के लिए उपयुक्त।", "pa": "ਸਾਫ਼ ਕਣਕ ਦੀ ਤੂੜੀ — ਡੇਅਰੀ ਤੇ ਚਾਰੇ ਲਈ ਯੋਗ।", "do": "साफ कणक दा तूड़ा — डेयरी ते चारे आस्तै ठीक।"},
                treatment_steps={"en": ["Store dry after harvesting.", "Connect with nearby dairy fodder buyer."], "hi": ["कटाई के बाद सूखा रखें।", "नजदीकी डेयरी खरीदार से जुड़ें।"], "pa": ["ਵਾਢੀ ਮਗਰੋਂ ਸੁੱਕਾ ਰੱਖੋ।", "ਨੇੜਲੇ ਡੇਅਰੀ ਖਰੀਦਦਾਰ ਨਾਲ ਜੁੜੋ।"], "do": ["कटाई दे बाद सुक्का रक्खो।", "नेड़ले डेयरी खरीदार कन्नै जुड़ो।"]},
                residue_advice={"en": "CLEAN residue: premium cattle-feed price available.", "hi": "स्वच्छ अवशेष: चारे का अच्छा मूल्य उपलब्ध है।", "pa": "ਸਾਫ਼ ਪਰਾਲੀ: ਚਾਰੇ ਦਾ ਵਧੀਆ ਭਾਅ ਉਪਲਬਧ ਹੈ।", "do": "साफ पराली: चारे दा बढ़िया मोल लब्भी सकदा ऐ।"},
                latitude=30.6948, longitude=76.7875, village="Hallo Majra", ai_provider="demo_fallback",
                created_at=now - dt.timedelta(days=2), updated_at=now - dt.timedelta(days=2),
            ),
        ]
        for d in diagnoses_data:
            if not db.get(Diagnosis, d.id):
                db.add(d)
        db.flush()

        # 5. Residues (1 contaminated wheat, 1 clean paddy, 1 clean wheat)
        residues_data = [
            Residues(
                id="res-dhanas-cont", farm_id="farm-dhanas-1", diagnosis_id="diag-rust-1",
                crop_type="wheat", quantity_kg=1800, health_status="contaminated",
                allowed_outlets=cont_out["allowed_outlets"], blocked_outlets=cont_out["blocked_outlets"],
                estimated_price_per_kg=estimate_price_per_kg("wheat", "contaminated"),
                status="available", availability_date=today + dt.timedelta(days=3),
                latitude=30.7642, longitude=76.7438, village="Dhanas", created_at=now,
            ),
            Residues(
                id="res-behlana-clean", farm_id="farm-behlana-1", diagnosis_id="diag-clean-1",
                crop_type="paddy", quantity_kg=3200, health_status="clean",
                allowed_outlets=clean_out["allowed_outlets"], blocked_outlets=clean_out["blocked_outlets"],
                estimated_price_per_kg=estimate_price_per_kg("paddy", "clean"),
                status="available", availability_date=today + dt.timedelta(days=2),
                latitude=30.6845, longitude=76.8091, village="Behlana", created_at=now,
            ),
            Residues(
                id="res-hallomajra-clean", farm_id="farm-hallomajra-1", diagnosis_id="diag-clean-2",
                crop_type="wheat", quantity_kg=2500, health_status="clean",
                allowed_outlets=clean_out["allowed_outlets"], blocked_outlets=clean_out["blocked_outlets"],
                estimated_price_per_kg=estimate_price_per_kg("wheat", "clean"),
                status="available", availability_date=today + dt.timedelta(days=4),
                latitude=30.6948, longitude=76.7875, village="Hallo Majra", created_at=now,
            ),
        ]
        for r in residues_data:
            if not db.get(Residues, r.id):
                db.add(r)

        # 6. Officer Advisory
        if not db.get(Advisories, "adv-dhanas-rust"):
            db.add(
                Advisories(
                    id="adv-dhanas-rust",
                    officer_id="user-officer-1",
                    title="Yellow Rust Alert — North Chandigarh",
                    issue_name="Yellow Rust (Stripe Rust)",
                    crop_type="wheat",
                    severity="high",
                    village="Dhanas",
                    radius_km=8.0,
                    latitude=30.7700,
                    longitude=76.7520,
                    message={
                        "en": "2 confirmed Yellow Rust cases reported around Dhanas & Khuda Lahora. Inspect wheat fields early morning and avoid selling infected straw as cattle feed.",
                        "hi": "धनास और खुदा लाहोरा के आसपास पीला रतुआ के 2 मामले मिले हैं। गेहूं की जांच करें और संक्रमित भूसा पशु चारे में न बेचें।",
                        "pa": "ਧਨਾਸ ਅਤੇ ਖੁੱਡਾ ਲਾਹੌਰਾ ਦੇ ਨੇੜੇ ਪੀਲੀ ਕੁੰਗੀ ਦੇ 2 ਮਾਮਲੇ ਮਿਲੇ ਹਨ। ਕਣਕ ਦੀ ਜਾਂਚ ਕਰੋ ਅਤੇ ਦੂਸ਼ਿਤ ਤੂੜੀ ਪਸ਼ੂ ਚਾਰੇ ਲਈ ਨਾ ਵੇਚੋ।",
                        "do": "धनास ते खुदा लाहोरा दे नेड़े पीला रतुआ दे 2 मामले लब्भे न। कणक दी जांच करो ते दूषित पराली चारे आस्तै मत बेचो।",
                    },
                    created_at=now,
                )
            )

        db.commit()
        print("Seeded CropCycle AI Chandigarh demo data successfully.")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
