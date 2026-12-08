"""Ultra Chemicals 10-product database, price loader, recommender, and quantity calculator.

All product data is loaded from data/products.json (editable without changing AI code).
Product prices are loaded from data/product_prices.csv and kept strictly separate from labour/job rates.
Never invents missing specifications, coverage, mixing ratios, or prices.
"""
import csv
import json
import math
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
PRODUCTS_JSON = os.path.join(ROOT, "data", "products.json")
PRICES_CSV = os.path.join(ROOT, "data", "product_prices.csv")

RECOMMENDATION_REASONS = {
    "ultra_seal": (
        "Documented elastomeric cementitious waterproof coating for roofs, basements, water tanks, and dead walls.",
        "Chhat, basement, pani ki tanki aur dead walls ke liye documented elastomeric cementitious waterproof coating hai.",
        "چھت، بیسمنٹ، پانی کی ٹینکی اور ڈیڈ والز کے لیے مستند ایلاسٹومیرک سیمنٹیٹیئس واٹر پروف کوٹنگ ہے۔",
    ),
    "ultra_seal_flex": (
        "Documented high-elastomeric (>500% elongation) waterproof system for plaster, concrete, roofs, and 2 mm crack bridging.",
        "Plaster, concrete, chhat aur 2 mm tak daraar bharne ke liye high-elastomeric waterproof system hai.",
        "پلاسٹر، کنکریٹ، چھت اور 2 ملی میٹر تک دراڑ بھرنے کے لیے ہائی ایلاسٹومیرک واٹر پروف سسٹم ہے۔",
    ),
    "ultra_pu_flex": (
        "Documented UV-resistant water-based PU liquid membrane for roofs, terraces, balconies, and moist surfaces.",
        "Chhat, terrace aur balcony ke liye UV-resistant water-based PU liquid membrane hai jo nami wali satah par bhi lag sakta hai.",
        "چھت، ٹیرس اور بالکونی کے لیے یو وی ریزسٹنٹ واٹر بیسڈ پی یو لیکوئڈ میمبرین ہے جو نم سطح پر بھی لگ سکتی ہے۔",
    ),
    "ultra_weather_guard": (
        "Documented siloxane penetrating water repellent for exterior brick, stone, stucco, and masonry against efflorescence.",
        "Bahar ki eent, pathar aur masonry deewaron ko pani aur shor (efflorescence) se bachane ke liye penetrating water repellent hai.",
        "بیرونی اینٹ، پتھر اور چنائی کی دیواروں کو پانی اور شور سے بچانے کے لیے پینیٹریٹنگ واٹر ریپیلنٹ ہے۔",
    ),
    "ultra_membrane_seal": (
        "Documented two-component flexible waterproof coating for roofs, basements, potable water tanks, and tile backing.",
        "Chhat, basement, pani ki tanki aur tile backing ke liye do-hisso wali flexible waterproof coating hai.",
        "چھت، بیسمنٹ، پانی کی ٹینکی اور ٹائل بیکنگ کے لیے دو اجزاء والی لچکدار واٹر پروف کوٹنگ ہے۔",
    ),
    "ultra_bitumen_emulsion": (
        "Documented bitumen emulsion protective waterproof coating for walls, floors, and below-ground concrete.",
        "Deewaron, farsh aur zameen ke neeche concrete ki waterproofing ke liye bitumen emulsion coating hai.",
        "دیواروں، فرش اور زیرِ زمین کنکریٹ کی واٹر پروفنگ کے لیے بٹومین ایملشن کوٹنگ ہے۔",
    ),
    "ultra_swelling_bar": (
        "Documented hydrophilic rubber waterstop strip for sealing concrete construction and contraction joints.",
        "Concrete joints (construction/contraction joints) mein pani rokne ke liye hydrophilic rubber waterstop strip hai.",
        "کنکریٹ کے جوڑوں میں پانی روکنے کے لیے ہائیڈروفلک ربڑ واٹر اسٹاپ پٹی ہے۔",
    ),
    "ultra_thermoshield": (
        "Documented UV-resistant PU waterproofing and heat-insulation coating for concrete roofs, metal, and water tanks.",
        "Concrete chhat, metal aur water tanks ke liye waterproofing aur garmi kam karne wali PU insulation coating hai.",
        "کنکریٹ کی چھت، دھات اور پانی کی ٹینکیوں کے لیے واٹر پروفنگ اور گرمی کم کرنے والی پی یو انسولیشن کوٹنگ ہے۔",
    ),
    "ultra_wall_putty": (
        "Documented white cement-based wall putty for finishing plastered walls/ceilings and preventing algae/fungus before paint.",
        "Plaster wali deewaron aur chhaton par paint se pehle hamwar satah banane aur fungus rokne ke liye white cement putty hai.",
        "پلاسٹر والی دیواروں اور چھتوں پر پینٹ سے پہلے ہموار سطح بنانے اور فنگس روکنے کے لیے وائٹ سیمنٹ پٹی ہے۔",
    ),
    "ultra_rapid_plug": (
        "Documented rapid-setting (~1 min) water-stopping mortar for emergency plugging of active leaks in pipes, basements, and cracks.",
        "Pipe, basement aur daraaron se behte pani ko fori (~1 minute mein) rokne ke liye rapid-setting water-stopping mortar hai.",
        "پائپ، بیسمنٹ اور دراڑوں سے بہتے پانی کو فوری (تقریباً 1 منٹ میں) روکنے کے لیے ریپڈ سیٹنگ واٹر اسٹاپنگ مارٹر ہے۔",
    ),
}

LANG_IDX = {"en": 0, "roman": 1, "ur": 2}


def load_products(path=None):
    """Load all 10 Ultra Chemicals products from JSON."""
    p = path or PRODUCTS_JSON
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def get_product(product_id, path=None):
    for item in load_products(path):
        if item["id"] == product_id:
            return item
    return None


def load_product_prices(path=None):
    """Load editable product_prices.csv. Only returns verified numeric prices as confirmed."""
    p = path or PRICES_CSV
    prices = {}
    if not os.path.exists(p):
        return prices
    with open(p, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            pid = (row.get("product_id") or "").strip()
            if not pid:
                continue
            raw_price = (row.get("price_pkr") or "").strip()
            status = (row.get("verification_status") or "unverified").strip().lower()
            val = None
            if raw_price:
                try:
                    num = float(raw_price)
                    if math.isfinite(num) and num > 0:
                        val = num
                except ValueError:
                    val = None
            prices[pid] = {
                "product_id": pid,
                "product_name": (row.get("product_name") or "").strip(),
                "pack_size": (row.get("pack_size") or "").strip(),
                "price_pkr": val if status == "verified" else None,
                "raw_price_pkr": val,
                "city": (row.get("city") or "").strip(),
                "verification_status": status,
                "source": (row.get("source") or "").strip(),
                "updated_date": (row.get("updated_date") or "").strip(),
            }
    return prices


def recommend_products(issue_type, note="", lang="en", max_items=3):
    """Recommend Ultra Chemicals products ONLY when documented catalogue applications match."""
    products = load_products()
    if issue_type in ("no_visible_issue", "unclear", "structural_crack"):
        return []
    note_l = (note or "").lower()
    issue_l = (issue_type or "").lower()
    idx = LANG_IDX.get(lang, 0)

    # Keyword boosts from user's note to narrow to the exact documented use case
    matches = []
    for prod in products:
        score = 0
        if issue_l in prod.get("issue_matches", []):
            score += 3
        if "roof" in note_l or "chhat" in note_l or "terrace" in note_l:
            if prod["id"] in ("ultra_pu_flex", "ultra_seal_flex", "ultra_seal", "ultra_membrane_seal"):
                score += 2
        if "tank" in note_l or "tanki" in note_l:
            if prod["id"] in ("ultra_seal", "ultra_membrane_seal"):
                score += 2
        if "bathroom" in note_l or "washroom" in note_l:
            if prod["id"] in ("ultra_seal", "ultra_seal_flex", "ultra_membrane_seal"):
                score += 2
        if "brick" in note_l or "exterior" in note_l or "stone" in note_l or "efflorescence" in note_l:
            if prod["id"] == "ultra_weather_guard":
                score += 2
        if ("active" in note_l or "running water" in note_l) and issue_l in ("water_cracks", "seepage"):
            if prod["id"] == "ultra_rapid_plug":
                score += 2
        if "paint" in note_l or "putty" in note_l or "peel" in note_l:
            if prod["id"] == "ultra_wall_putty" and issue_l == "plaster_peeling":
                score += 2
        if score > 0:
            reason = RECOMMENDATION_REASONS.get(prod["id"], ("", "", ""))[idx]
            matches.append((score, prod, reason))

    matches.sort(key=lambda x: (-x[0], x[1]["name"]))
    return [{"product": m[1], "reason": m[2]} for m in matches[:max_items]]


def calculate_quantity(product_id, area_sqft, coats=None, prices_path=None):
    """Calculate required quantity and packs using documented coverage and pack sizes ONLY.

    If coverage is missing or unclear (coverage_calculable=False), does NOT calculate quantity.
    """
    prod = get_product(product_id)
    if not prod:
        return {"calculable": False, "error": "Product not found"}
    if area_sqft is None or not math.isfinite(float(area_sqft)) or float(area_sqft) <= 0:
        return {"calculable": False, "error": "Area must be greater than zero"}

    area = float(area_sqft)
    if not prod.get("coverage_calculable"):
        return {
            "calculable": False,
            "product_id": prod["id"],
            "product_name": prod["name"],
            "area_sqft": area,
            "coverage_text": prod.get("coverage_text", "Not available"),
            "basis": prod.get("coverage_basis", "Documented coverage is not available for calculation."),
            "data_flags": prod.get("data_flags", []),
            "packs_min": None,
            "packs_max": None,
            "total_kg_min": None,
            "total_kg_max": None,
            "unit_price_pkr": None,
            "material_cost_min": None,
            "material_cost_max": None,
        }

    rec_coats = prod.get("recommended_coats") or 1
    used_coats = int(coats) if (coats and prod.get("supports_coats")) else rec_coats
    coat_factor = 1.0  # Catalogue system coverage is not a per-coat rate.
    effective_area = area * coat_factor

    cov_min = float(prod["coverage_sqft_per_pack_min"])  # conservative (more packs)
    cov_max = float(prod["coverage_sqft_per_pack_max"])  # optimistic (fewer packs)
    pack_kg = float(prod["default_pack_kg"])

    packs_min = max(1, math.ceil(effective_area / cov_max))
    packs_max = max(1, math.ceil(effective_area / cov_min))
    total_kg_min = round(packs_min * pack_kg, 2)
    total_kg_max = round(packs_max * pack_kg, 2)

    prices = load_product_prices(prices_path)
    pinfo = prices.get(prod["id"], {})
    unit_price = pinfo.get("price_pkr")  # None unless verified
    # A verified price for a different pack must never be multiplied by these packs.
    if pinfo.get("pack_size") and not str(pack_kg).rstrip("0").rstrip(".") + " kg" in pinfo["pack_size"]:
        unit_price = None
    mat_min = round(packs_min * unit_price, 2) if unit_price is not None else None
    mat_max = round(packs_max * unit_price, 2) if unit_price is not None else None

    return {
        "calculable": True,
        "product_id": prod["id"],
        "product_name": prod["name"],
        "pack_label": next(pack["label"] for pack in prod["pack_sizes"] if pack.get("unit") == "kg" and pack.get("qty") == pack_kg),
        "pack_kg": pack_kg,
        "area_sqft": area,
        "coats": used_coats,
        "recommended_coats": rec_coats,
        "coverage_text": prod["coverage_text"],
        "basis": prod["coverage_basis"],
        "data_flags": prod.get("data_flags", []),
        "packs_min": packs_min,
        "packs_max": packs_max,
        "total_kg_min": total_kg_min,
        "total_kg_max": total_kg_max,
        "unit_price_pkr": unit_price,
        "price_status": pinfo.get("verification_status", "unverified"),
        "material_cost_min": mat_min,
        "material_cost_max": mat_max,
    }
