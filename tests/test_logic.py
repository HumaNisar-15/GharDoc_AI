"""Offline automated tests for GharDoc AI business logic, auth, DB, products, pricing, i18n, and 3-language PDFs."""
import io
import os
import re
import sys
import tempfile

from PIL import Image
from pypdf import PdfReader

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import ai_engine
import authentication
import config
import content
import database
import diagnosis
import i18n
import pdf_report
import pricing
import product_database
import risk_rules


def test_all_10_ultra_products_and_conflicts():
    prods = product_database.load_products()
    assert len(prods) == 10
    names = [p["name"] for p in prods]
    for expected in [
        "Ultra Seal", "Ultra Seal Flex", "Ultra PU Flex", "Ultra Weather-Guard",
        "Ultra Membrane Seal", "Ultra Bitumen Emulsion", "Ultra Swelling Bar",
        "Ultra Thermoshield", "Ultra Wall Putty", "Ultra Rapid Plug",
    ]:
        assert expected in names

    # Verify flagged catalogue conflicts & missing coverage
    by_id = {p["id"]: p for p in prods}
    assert any("2 years" in f and "12 months" in f for f in by_id["ultra_seal_flex"]["data_flags"])
    assert any("0.18-0.20" in f for f in by_id["ultra_rapid_plug"]["data_flags"])
    assert any("Solvent free" in f and "flammable" in f for f in by_id["ultra_bitumen_emulsion"]["data_flags"])
    assert any("87 sq ft" in f for f in by_id["ultra_pu_flex"]["data_flags"])
    assert any("100-150 sq ft" in f for f in by_id["ultra_weather_guard"]["data_flags"])

    # Missing/unclear coverage must NOT calculate quantity
    for pid in ("ultra_bitumen_emulsion", "ultra_seal_flex", "ultra_swelling_bar", "ultra_rapid_plug", "ultra_weather_guard"):
        res = product_database.calculate_quantity(pid, 200)
        assert res["calculable"] is False

    # Documented coverage calculates packs and leaves unverified price as None
    res_seal = product_database.calculate_quantity("ultra_seal", 200)
    assert res_seal["calculable"] is True
    assert res_seal["packs_min"] == 2
    assert res_seal["unit_price_pkr"] is None
    assert res_seal["material_cost_min"] is None


def test_city_wise_pricing_and_unverified_exclusion():
    df_lhr = pricing.load_rates(city="Lahore")
    assert len(df_lhr) == 18
    verified = pricing.priced(df_lhr, verified_only=True)
    assert set(verified["id"]) == {"R01", "R02", "R03"}

    # Unverified rate R07 (Rs 40-140 per room) must be excluded from confirmed totals
    cost = diagnosis.build_cost_breakdown(["R01", "R07"], city="Lahore", area_sqft=100, lang="en")
    assert [e["id"] for e in cost["verified_labour"]] == ["R01"]
    assert [u["id"] for u in cost["unverified_labour"]] == ["R07"]
    assert cost["confirmed_total_min"] == 2000.0
    assert cost["confirmed_total_max"] == 8000.0

    # Other cities must never use Lahore rates as confirmed
    cost_khi = diagnosis.build_cost_breakdown(["R01"], city="Karachi", area_sqft=100, lang="en")
    assert cost_khi["city_has_verified_rates"] is False
    assert cost_khi["verified_labour"] == []
    assert cost_khi["confirmed_total_min"] is None


def test_auth_recovery_and_user_isolation():
    tmp = tempfile.mkdtemp()
    db = os.path.join(tmp, "test.db")
    udir = os.path.join(tmp, "uploads")

    ok1, r1 = authentication.signup("user_one", "one@example.com", "Pass1234!", "User One", "Lahore", "en", db_path=db)
    ok2, r2 = authentication.signup("user_two", "two@example.com", "Pass1234!", "User Two", "Karachi", "ur", db_path=db)
    assert ok1 and ok2

    # Save diagnosis for user 1
    scan = {"d": {"issue_type": "dampness", "confidence": 0.9}, "level": "yellow", "model": "test"}
    did = database.save_diagnosis(r1["user"]["id"], "GD-TEST-1", "Lahore", "en", b"jpg", b"thumb", scan, db_path=db, upload_dir=udir)
    assert len(database.list_diagnoses(r1["user"]["id"], db_path=db)) == 1
    assert len(database.list_diagnoses(r2["user"]["id"], db_path=db)) == 0
    assert database.get_diagnosis(did, r2["user"]["id"], db_path=db) is None

    # Feedback isolation
    database.save_feedback(did, r1["user"]["id"], 5, 5, 4, 4, "Helpful", db_path=db)
    assert len(database.get_feedback_for_diagnosis(did, r1["user"]["id"], db_path=db)) == 1
    try:
        database.save_feedback(did, r2["user"]["id"], 1, 1, 1, 1, "Hack", db_path=db)
        raise AssertionError("Should reject cross-user feedback")
    except PermissionError:
        pass

    # One-time recovery code works once and is invalidated
    ok_rec, _ = authentication.recover_password("user_one", r1["recovery_code"], "NewPass99!", db_path=db)
    assert ok_rec
    ok_rec2, code2 = authentication.recover_password("user_one", r1["recovery_code"], "Another99!", db_path=db)
    assert not ok_rec2 and code2 == "auth_err_recovery_used"
    ok_login, _ = authentication.login("user_one", "NewPass99!", db_path=db)
    assert ok_login


def test_risk_rules_only_escalate():
    base = {"issue_type": "dampness", "risk_level": "green", "confidence": 0.9, "flags": {}}
    assert risk_rules.apply_rules(base)[0] == "green"
    assert risk_rules.apply_rules({**base, "issue_type": "structural_crack"})[0] == "red"
    assert risk_rules.apply_rules({**base, "risk_level": "red", "confidence": 0.95})[0] == "red"


def test_pdfs_all_three_languages_strict():
    buf = io.BytesIO()
    Image.new("RGB", (120, 90), (180, 175, 165)).save(buf, format="JPEG")
    photo = buf.getvalue()
    rec = {
        "report_id": "GD-TEST-PDF",
        "created_at": "2026-12-06",
        "city": "Lahore",
        "level": "yellow",
        "d": {
            "issue_type": "dampness",
            "confidence": 0.85,
            "reason": "Deewar par seelan hai.",
            "visible_observations": ["Seelan ke dhabbay"],
            "probable_causes": ["Nami ka risao"],
            "risks_if_ignored": ["Plaster girna"],
            "repair_method": "Waterproof coat",
            "recommended_fixes": ["Satah saaf karein"],
            "safety_precautions": ["Dastanay pehnein"],
            "questions": ["Barish mein barhti hai?"],
            "worker_type": "mason",
        },
        "recommended_products": [{"id": "ultra_seal", "name": "Ultra Seal", "pages": [2, 3], "reason": "Chhat aur deewar ke liye."}],
        "cost": diagnosis.build_cost_breakdown(["R01"], "Lahore", area_sqft=100, product_id="ultra_seal", lang="roman"),
    }

    for lang in ("en", "roman", "ur"):
        pdf_bytes = pdf_report.generate_pdf_bytes(rec, lang=lang, photo_bytes=photo)
        assert pdf_bytes.startswith(b"%PDF")
        reader = PdfReader(io.BytesIO(pdf_bytes))
        assert len(reader.pages) >= 1
        text = "".join(p.extract_text() or "" for p in reader.pages)
        if lang == "roman":
            # Roman Urdu PDF must contain ZERO Urdu/Arabic script characters
            assert not re.search(r"[\u0600-\u06FF]", text), "Urdu script leaked into Roman Urdu PDF"


def test_i18n_complete():
    for k, v in i18n.STR.items():
        assert len(v) == 3 and all(v), k
        # Roman Urdu (index 1) must not contain Urdu script
        assert not re.search(r"[\u0600-\u06FF]", v[1]), f"Urdu script in Roman Urdu key {k}"
