"""High-level diagnosis orchestration, product matching, and detailed cost breakdown."""
import secrets
from datetime import datetime

import ai_engine
import pricing
import product_database
import risk_rules


def generate_report_id():
    return "GD-%s-%s" % (datetime.now().strftime("%Y%m%d"), secrets.token_hex(8).upper())


def build_cost_breakdown(work_ids, city, area_sqft=0, product_id=None, coats=None, lang="en", rates_path=None, prices_path=None):
    """Build a detailed cost breakdown keeping product prices separate from labour/job rates.

    - Excludes unverified rates from confirmed totals.
    - Never uses Lahore rates as confirmed rates for another city.
    - Shows 'Not available' for product prices until verified prices are supplied.
    """
    df_city = pricing.load_rates(path=rates_path, city=city)
    verified_labour = pricing.estimate(work_ids, df_city, qty=area_sqft, verified_only=True, lang=lang)
    pending = pricing.pending(work_ids, df_city, lang=lang)
    unverified_labour = [w for w in pending if w["verification_status"] != "verified"]
    missing_prices = [w for w in pending if w["verification_status"] == "verified"]
    all_df = pricing.load_rates(path=rates_path)
    city_ids = set(df_city["id"])
    for wid in dict.fromkeys(work_ids):
        if wid not in city_ids:
            source = all_df[all_df["id"] == wid]
            fallback = source.iloc[0]["kaam"] if not source.empty else wid
            missing_prices.append({"id": wid, "kaam": pricing.translate_rate_name(wid, fallback, lang),
                                   "unit": "", "reason": "city_price_missing"})
    missing_quantities = [e for e in verified_labour if e["total_min"] is None]

    prod_calc = None
    if product_id and area_sqft and float(area_sqft) > 0:
        prod_calc = product_database.calculate_quantity(product_id, area_sqft, coats=coats, prices_path=prices_path)

    labour_total_min = sum(e["total_min"] for e in verified_labour if e["total_min"] is not None)
    labour_total_max = sum(e["total_max"] for e in verified_labour if e["total_max"] is not None)
    has_labour_total = any(e["total_min"] is not None for e in verified_labour)

    mat_min = prod_calc["material_cost_min"] if (prod_calc and prod_calc.get("calculable")) else None
    mat_max = prod_calc["material_cost_max"] if (prod_calc and prod_calc.get("calculable")) else None

    confirmed_total_min = None
    confirmed_total_max = None
    if has_labour_total and mat_min is not None:
        confirmed_total_min = labour_total_min + mat_min
        confirmed_total_max = labour_total_max + mat_max
    elif has_labour_total:
        confirmed_total_min = labour_total_min
        confirmed_total_max = labour_total_max
    elif mat_min is not None:
        confirmed_total_min = mat_min
        confirmed_total_max = mat_max

    if product_id and mat_min is None:
        product = product_database.get_product(product_id)
        missing_prices.append({"id": product_id, "kaam": product["name"] if product else product_id,
                               "unit": "", "reason": "product_price_missing"})
    return {
        "city": city,
        "city_has_verified_rates": not pricing.priced(df_city, verified_only=True).empty,
        "area_sqft": float(area_sqft or 0),
        "verified_labour": verified_labour,
        "unverified_labour": unverified_labour,
        "missing_prices": missing_prices,
        "missing_quantities": missing_quantities,
        "is_complete": not bool(unverified_labour or missing_prices or missing_quantities or (product_id and not prod_calc)),
        "labour_total_min": labour_total_min if has_labour_total else None,
        "labour_total_max": labour_total_max if has_labour_total else None,
        "product_calc": prod_calc,
        "material_cost_min": mat_min,
        "material_cost_max": mat_max,
        "additional_costs": None,
        "confirmed_total_min": confirmed_total_min,
        "confirmed_total_max": confirmed_total_max,
    }


def run_diagnosis(images, note, city="Lahore", area_sqft=0, lang="en"):
    """Run AI diagnosis, apply risk_rules, match Ultra Chemicals products, and build cost breakdown."""
    all_rates = pricing.load_rates()
    data, model = ai_engine.diagnose(images, note, all_rates, lang=lang)
    level, reasons, need_more = risk_rules.apply_rules(data)
    recommended_products = product_database.recommend_products(data["issue_type"], note=note, lang=lang)
    top_product_id = recommended_products[0]["product"]["id"] if recommended_products else None
    cost = build_cost_breakdown(
        data["work_ids"],
        city=city,
        area_sqft=area_sqft,
        product_id=top_product_id,
        lang=lang,
    )
    return {
        "report_id": generate_report_id(),
        "d": data,
        "level": level,
        "reasons": reasons,
        "need_more": need_more,
        "qty": area_sqft,
        "city": city,
        "lang": lang,
        "model": model,
        "recommended_products": [
            {"id": item["product"]["id"], "name": item["product"]["name"], "reason": item["reason"],
             "pages": item["product"]["catalogue_pages"]}
            for item in recommended_products
        ],
        "cost": cost,
    }
