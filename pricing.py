"""City-wise PKR cost estimates and contractor quote checks.

- Preserves original Lahore rates in data/rates.csv without silently modifying them.
- Excludes unverified or questionable rates from confirmed cost totals.
- Never uses Lahore rates as confirmed rates for another city.
- Provides complete 3-language translations for rate item names and units.
"""
import os

import pandas as pd

import config

COLS = [
    "id", "kaam", "unit", "min_rs", "max_rs", "shehar", "tareekh",
    "sources", "Materials", "verification_status", "review_note",
]
ROOT = os.path.dirname(os.path.abspath(__file__))

SUPPORTED_CITIES = [
    "Lahore", "Karachi", "Islamabad", "Rawalpindi",
    "Faisalabad", "Multan", "Peshawar", "Quetta",
]

# 3-language translations for rate descriptions: id -> (EN, Roman Urdu, Urdu)
RATE_NAMES = {
    "R01": ("Damp wall treatment (chemical / waterproof coat)", "Seelan wali deewar ka treatment (chemical / waterproof coat)", "سیلن والی دیوار کا علاج (کیمیکل / واٹر پروف کوٹ)"),
    "R02": ("Roof waterproofing / dampness treatment", "Chhat ki waterproofing / seelan ka ilaj", "چھت کی واٹر پروفنگ / سیلن کا علاج"),
    "R03": ("Plaster repair", "Plaster ki marammat", "پلاسٹر کی مرمت"),
    "R04": ("Hairline crack filling (filler / putty)", "Hairline daraar bharna (filler / putty)", "باریک دراڑ بھرنا (فلر / پٹی)"),
    "R05": ("Deep crack repair (epoxy / injection - with engineer advice)", "Gehri daraar ki repair (epoxy / injection - engineer ke mashwaray se)", "گہری دراڑ کی مرمت (ایپوکسی / انجیکشن - انجینئر کے مشورے سے)"),
    "R06": ("Wall putty + paint", "Deewar par putty + paint", "دیوار پر پٹی اور پینٹ"),
    "R07": ("Complete room painting", "Kamre ka mukammal paint", "کمرے کا مکمل پینٹ"),
    "R08": ("Pipe leak repair", "Pipe leak ki marammat", "پائپ لیک کی مرمت"),
    "R09": ("Bathroom leakage repair", "Bathroom ki leakage ka hal", "باتھ روم کی لیکیج کا حل"),
    "R10": ("Water tank leakage repair", "Pani ki tanki ki leakage", "پانی کی ٹینکی کی لیکیج"),
    "R11": ("Mason daily wage", "Mistri ki dihari", "مستری کی دیہاڑی"),
    "R12": ("Labourer daily wage", "Mazdoor ki dihari", "مزدور کی دیہاڑی"),
    "R13": ("Painter daily wage", "Painter ki dihari", "پینٹر کی دیہاڑی"),
    "R14": ("Tile / grout repair", "Tile / grout ki marammat", "ٹائل / گراؤٹ کی مرمت"),
    "R15": ("Full wall re-plastering", "Plaster dobara karna (poori deewar)", "پلاسٹر دوبارہ کرنا (پوری دیوار)"),
    "R16": ("Drain leakage repair", "Nali / drain ki leakage", "نالی / ڈرین کی لیکیج"),
    "R17": ("Roof crack filling", "Chhat ki daraar bharna", "چھت کی دراڑ بھرنا"),
    "R18": ("Wall damp proof course (DPC) / injection", "Deewar ka damp proof course / injection", "دیوار کا ڈیمپ پروف کورس / انجیکشن"),
}

UNIT_NAMES = {
    "per sq ft": ("per sq ft", "fi sq ft", "فی مربع فٹ"),
    "per ft": ("per ft", "fi ft", "فی فٹ"),
    "per room": ("per room", "fi kamra", "فی کمرہ"),
    "per kaam": ("per job", "fi kaam", "فی کام"),
    "per din": ("per day", "fi din", "فی دن"),
}

LANG_IDX = {"en": 0, "roman": 1, "ur": 2}


def translate_rate_name(rate_id, fallback_kaam, lang="en"):
    idx = LANG_IDX.get(lang, 0)
    if rate_id in RATE_NAMES:
        return RATE_NAMES[rate_id][idx]
    return str(fallback_kaam)


def translate_unit(unit_str, lang="en"):
    idx = LANG_IDX.get(lang, 0)
    key = str(unit_str or "").strip().lower()
    if key in UNIT_NAMES:
        return UNIT_NAMES[key][idx]
    return str(unit_str or "")


def load_rates(path=None, city=None):
    """Load the rate table. Optionally filter by city (never falling back to Lahore)."""
    path = path or os.path.join(ROOT, config.RATES_CSV)
    try:
        df = pd.read_csv(path)
    except Exception:
        return pd.DataFrame(columns=COLS)
    # Backward compatibility with older CSVs using 'source' instead of 'sources'
    if "source" in df.columns and "sources" not in df.columns:
        df["sources"] = df["source"]
    for c in COLS:
        if c not in df.columns:
            df[c] = "" if c in ("sources", "Materials", "review_note", "shehar", "tareekh") else None
    df["min_rs"] = pd.to_numeric(df["min_rs"], errors="coerce")
    df["max_rs"] = pd.to_numeric(df["max_rs"], errors="coerce")
    df["id"] = df["id"].astype(str).str.strip()
    df["shehar"] = df["shehar"].fillna("").astype(str).str.strip()
    df["verification_status"] = (
        df["verification_status"].fillna("verified").astype(str).str.strip().str.lower()
    )
    if city:
        df = df[df["shehar"].str.lower() == city.strip().lower()].copy()
    return df[COLS]


def priced(df, verified_only=True):
    """Rows where min_rs and max_rs are filled in (and verified if verified_only=True)."""
    mask = (df["min_rs"].notna() & df["max_rs"].notna() & (df["min_rs"] >= 0)
            & (df["max_rs"] >= df["min_rs"]))
    if verified_only and "verification_status" in df.columns:
        mask = mask & (df["verification_status"] == "verified")
    return df[mask]


def unverified_rows(df):
    """Rows that have numbers but are marked unverified/questionable."""
    if "verification_status" not in df.columns:
        return df.iloc[0:0]
    return df[df["min_rs"].notna() & df["max_rs"].notna() & (df["verification_status"] != "verified")]


def prompt_options(df):
    """Work list shown to the AI (ID and name only, never prices)."""
    return "\n".join("%s: %s (%s)" % (r.id, r.kaam, r.unit) for r in df.itertuples())


def estimate(work_ids, df, qty=0, verified_only=True, lang="en"):
    """Rate range for each priced work item. Unverified rates are excluded from confirmed totals."""
    out = []
    p = priced(df, verified_only=verified_only).set_index("id")
    for wid in dict.fromkeys(work_ids):
        if wid not in p.index:
            continue
        r = p.loc[wid]
        if isinstance(r, pd.DataFrame):
            r = r.iloc[0]
        item = {
            "id": wid,
            "kaam": translate_rate_name(wid, r["kaam"], lang),
            "unit": translate_unit(r["unit"], lang),
            "raw_unit": str(r["unit"]),
            "min": float(r["min_rs"]),
            "max": float(r["max_rs"]),
            "shehar": str(r["shehar"]),
            "verification_status": str(r["verification_status"]),
            "total_min": None,
            "total_max": None,
        }
        if qty and "sq ft" in str(r["unit"]).lower():
            item["total_min"] = item["min"] * qty
            item["total_max"] = item["max"] * qty
        out.append(item)
    return out


def pending(work_ids, df, lang="en"):
    """Work items chosen by the AI that exist in the table but are unverified or have no price yet."""
    p_ids = set(priced(df, verified_only=True)["id"])
    rows = df.set_index("id")
    out = []
    for w in dict.fromkeys(work_ids):
        if w in rows.index and w not in p_ids:
            r = rows.loc[w]
            if isinstance(r, pd.DataFrame):
                r = r.iloc[0]
            out.append(
                {
                    "id": w,
                    "kaam": translate_rate_name(w, r["kaam"], lang),
                    "unit": translate_unit(r["unit"], lang),
                    "verification_status": str(r.get("verification_status", "unverified")),
                    "review_note": str(r.get("review_note", "") or ""),
                }
            )
    return out


COLOR = {"very_low": "yellow", "fair": "green", "slightly_high": "yellow", "very_high": "red"}


def quote_check(job_id, qty, quote, df):
    p = priced(df, verified_only=True).set_index("id")
    if job_id not in p.index or qty <= 0:
        return None
    r = p.loc[job_id]
    if isinstance(r, pd.DataFrame):
        r = r.iloc[0]
    low, high = float(r["min_rs"]) * qty, float(r["max_rs"]) * qty
    if quote < low * config.QUOTE_LOW_FACTOR:
        v = "very_low"
    elif quote <= high:
        v = "fair"
    elif quote <= high * config.QUOTE_HIGH_FACTOR:
        v = "slightly_high"
    else:
        v = "very_high"
    return {"verdict": v, "low": low, "high": high, "color": COLOR[v]}
