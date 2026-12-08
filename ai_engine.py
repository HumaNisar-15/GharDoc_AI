"""Gemini integration: send photos, receive JSON, retry and fall back between models.

Errors are raised as AIUnavailable(code). The app translates the code with i18n key "err_<code>",
so users always see a clear message in their own language.
"""
import io
import json
import os
import re
import time

from PIL import Image, ImageOps

import config

ISSUE_TYPES = [
    "dampness", "seepage", "roof_leakage", "bathroom_leakage",
    "hairline_crack", "structural_crack", "water_cracks",
    "plaster_peeling", "pipe_leak", "no_visible_issue", "unclear",
]
WORKERS = ["plumber", "mason", "painter", "engineer"]
CHANGES = ["bigger", "same", "smaller", "unclear"]
ERROR_CODES = ["no_key", "bad_key", "busy", "parse"]

LANG_RULE = {
    "roman": ("Write ALL text fields in Roman Urdu: Urdu written with English letters, simple everyday words, "
              "short sentences (example: 'Ye deewar par seelan lagti hai'). Do NOT use Urdu/Arabic script or English explanatory sentences."),
    "en": "Write ALL text fields in simple, short English that an ordinary homeowner can understand.",
    "ur": ("Write ALL text fields in Urdu using proper Urdu script (example: 'یہ دیوار پر سیلن لگتی ہے'). "
           "Use simple everyday words and short sentences. Do NOT use Roman Urdu or English explanatory sentences. "
           "Keep official product names and technical units accurate."),
}


class AIUnavailable(Exception):
    """The AI could not be reached or understood. `code` maps to an i18n message."""

    def __init__(self, code, detail=""):
        super().__init__(code if not detail else "%s: %s" % (code, detail))
        self.code = code if code in ERROR_CODES else "busy"
        self.detail = detail


def prepare_image(file_like):
    """Fix rotation, convert to RGB, downsize and return JPEG bytes."""
    img = Image.open(file_like)
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((config.MAX_IMAGE_PX, config.MAX_IMAGE_PX))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def make_thumb(data, px=240):
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((px, px))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=75)
    return buf.getvalue()


def get_api_key():
    """Read the key from the environment or Streamlit secrets. It is never sent to the browser."""
    key = os.environ.get("GEMINI_API_KEY")
    if key:
        return key
    try:
        import streamlit as st
        return st.secrets["GEMINI_API_KEY"]
    except Exception:
        return None


def is_configured():
    return bool(get_api_key())


def parse_json(text):
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        data = json.loads(t)
    except Exception:
        a, b = t.find("{"), t.rfind("}")
        if a == -1 or b <= a:
            raise ValueError("AI response was not JSON")
        data = json.loads(t[a:b + 1])
    if isinstance(data, list):
        data = next((x for x in data if isinstance(x, dict)), {})
    if not isinstance(data, dict):
        raise ValueError("AI response was not JSON")
    return data


def _client(key):
    from google import genai
    return genai.Client(api_key=key)


def _error_kind(error):
    """Classify Gemini API failures for safe fallback decisions."""
    msg = " ".join(str(error).replace("\\n", " ").split()).lower()
    if any(x in msg for x in ("api key not valid", "api_key_invalid", "permission_denied",
                              "unauthenticated", "invalid api key", "403")):
        return "bad_key"
    if any(x in msg for x in ("not_found", "model_not_found", "404")):
        return "model_missing"
    if any(x in msg for x in ("resource_exhausted", "quota", "rate limit", "429")):
        return "quota"
    if any(x in msg for x in ("503", "unavailable", "deadline", "timeout", "500", "502", "504")):
        return "temporary"
    return "other"


def _call(parts):
    """Try configured models in order, retrying transient failures only."""
    key = get_api_key()
    if not key:
        raise AIUnavailable("no_key")
    from google.genai import types
    client = _client(key)
    cfg = types.GenerateContentConfig(response_mime_type="application/json", temperature=0.2, max_output_tokens=16384)
    last = None
    models = list(dict.fromkeys(getattr(config, "MODELS", []) or []))
    if not models:
        raise AIUnavailable("busy", "No Gemini models are configured")
    for model in models:
        for attempt in range(max(1, int(getattr(config, "RETRIES_PER_MODEL", 1)))):
            try:
                resp = client.models.generate_content(model=model, contents=parts, config=cfg)
                candidates = getattr(resp, "candidates", None) or []
                finish = str(getattr(candidates[0], "finish_reason", "")) if candidates else ""
                if "MAX_TOKENS" in finish:
                    last = ValueError("truncated response")
                    break
                response_text = getattr(resp, "text", None)
                if response_text:
                    try:
                        parse_json(response_text)
                    except (ValueError, TypeError):
                        last = ValueError("invalid JSON response")
                        break
                    return response_text, model
                last = RuntimeError("empty response")
                break
            except Exception as error:  # noqa: BLE001
                last = error
                kind = _error_kind(error)
                if kind == "bad_key":
                    raise AIUnavailable("bad_key") from error
                if kind == "model_missing":
                    break
                if kind == "quota":
                    # Quota may be shared project-wide: do not hammer this model.
                    break
                if kind == "temporary" and attempt + 1 < config.RETRIES_PER_MODEL:
                    time.sleep(config.RETRY_WAIT_SEC * (attempt + 1))
                    continue
                break
    raise AIUnavailable("parse" if isinstance(last, ValueError) else "busy")



def _image_parts(images):
    from google.genai import types
    return [types.Part.from_bytes(data=b, mime_type="image/jpeg") for b in images]


DIAG_PROMPT = """You are a cautious waterproofing and home-repair inspection assistant for houses in Pakistan.
Focus on waterproofing problems: wall dampness, seepage, roof leakage, bathroom leakage, water-related cracks, peeling paint/plaster caused by moisture, and pipe leakage.
Separate visible observations from possible causes. Never claim that a photo confirms hidden structural damage.
Look at the wall/building photo(s) and the owner's note. Reply ONLY with one single JSON object (not a list):
{
 "is_wall_photo": true or false,
 "issue_type": one of __ISSUES__,
 "visible_observations": [2 to 4 short factual observations of what is directly visible in the photo],
 "probable_causes": [up to 3 short possible causes, clearly framed as possibilities],
 "confidence": number from 0 to 1,
 "risk_level": "green" or "yellow" or "red",
 "urgency": "1 short sentence on how soon to act",
 "risks_if_ignored": [2 to 3 short risks if left untreated],
 "reason": "2-3 simple sentences summarizing the problem for an ordinary person",
 "repair_method": "1-2 short sentences describing the recommended repair approach",
 "safety_precautions": [2 to 3 short safety precautions],
 "worker_type": one of __WORKERS__,
 "work_ids": [IDs chosen ONLY from the list below, can be empty],
 "questions": [3 to 5 follow-up questions to clarify the problem or ask the worker],
 "recommended_fixes": [3 to 5 short practical step-by-step instructions, in order],
 "diy_ok": true only if the problem is purely cosmetic and safe for the owner to fix alone, otherwise false,
 "need_more_photos": true or false,
 "flags": {
   "near_structural_element": crack or damage near a column, beam or roof edge,
   "stair_step_or_diagonal": crack runs diagonal or in a stair-step pattern,
   "wide_or_widening": crack looks wide or is reported to be growing,
   "recurring_or_spreading": damp or damage is spreading or keeps coming back
 }
}
__LANG__
Keep JSON keys and the enum values above in English exactly as written.
Be cautious: if unsure choose the higher risk and set need_more_photos to true. Never invent prices or product specifications.
Never say a building is safe. Never claim a photo confirms hidden structural damage. If the photo is not a wall or building surface, set is_wall_photo to false.
Allowed work IDs:
__WORKS__
Owner's note: __NOTE__"""

TRACK_PROMPT = """You compare two photos of the SAME wall crack. The first photo is the OLDER one
(date: __OLD__), the second is the NEWER one (date: __NEW__). Reply ONLY with one JSON object:
{
 "change": one of __CHANGES__,
 "explanation": "2 simple sentences about what you see",
 "advice": "1-2 simple sentences"
}
__LANG__
Keep JSON keys and the "change" value in English exactly as written.
Be cautious. If the photos are taken from different angles or distances and you cannot be sure, use "unclear"."""


def _num(x, default=0.0):
    try:
        return max(0.0, min(1.0, float(x)))
    except Exception:
        return default


def _lst(d, k, n):
    v = d.get(k) or []
    return [str(x) for x in v if x is not None] if isinstance(v, list) else []


def normalize_diagnosis(d, valid_ids):
    flags_in = d.get("flags") if isinstance(d.get("flags"), dict) else {}
    issue = d.get("issue_type") if d.get("issue_type") in ISSUE_TYPES else "unclear"
    risk = d.get("risk_level") if d.get("risk_level") in ("green", "yellow", "red") else "yellow"
    worker = d.get("worker_type") if d.get("worker_type") in WORKERS else "engineer"
    raw_ids = d.get("work_ids")
    ids = list(dict.fromkeys(w for w in raw_ids if isinstance(w, str) and w in valid_ids)) if isinstance(raw_ids, list) else []
    return {
        "is_wall_photo": d.get("is_wall_photo") is True,
        "issue_type": issue,
        "visible_observations": _lst(d, "visible_observations", 4),
        "probable_causes": _lst(d, "probable_causes", 3),
        "confidence": _num(d.get("confidence")),
        "risk_level": risk,
        "urgency": str(d.get("urgency") or ""),
        "risks_if_ignored": _lst(d, "risks_if_ignored", 3),
        "reason": str(d.get("reason") or ""),
        "repair_method": str(d.get("repair_method") or ""),
        "safety_precautions": _lst(d, "safety_precautions", 3),
        "worker_type": worker,
        "work_ids": ids,
        "questions": _lst(d, "questions", 5),
        "recommended_fixes": _lst(d, "recommended_fixes", 5),
        "diy_ok": d.get("diy_ok") is True,
        "need_more_photos": d.get("need_more_photos") is not False,
        "flags": {k: flags_in.get(k) is True for k in
                  ("near_structural_element", "stair_step_or_diagonal",
                   "wide_or_widening", "recurring_or_spreading")},
    }


def diagnose(images, note, rates_df, lang="en"):
    """images: list of prepare_image() bytes. Returns (normalized dict, model name)."""
    valid_ids = set(rates_df["id"].tolist())
    works = "\n".join("%s: %s" % (r.id, r.kaam) for r in rates_df.itertuples()) or "(none)"
    prompt = (DIAG_PROMPT.replace("__ISSUES__", str(ISSUE_TYPES)).replace("__WORKERS__", str(WORKERS))
              .replace("__LANG__", LANG_RULE.get(lang, LANG_RULE["en"])).replace("__WORKS__", works)
              .replace("__NOTE__", (note or "none").strip()))
    text, model = _call(_image_parts(images) + [prompt])
    try:
        data = parse_json(text)
    except ValueError as e:
        raise AIUnavailable("parse") from e
    return normalize_diagnosis(data, valid_ids), model


def track(old_img, new_img, old_date, new_date, lang="en"):
    prompt = (TRACK_PROMPT.replace("__OLD__", str(old_date)).replace("__NEW__", str(new_date))
              .replace("__CHANGES__", str(CHANGES)).replace("__LANG__", LANG_RULE.get(lang, LANG_RULE["en"])))
    text, model = _call(_image_parts([old_img, new_img]) + [prompt])
    try:
        d = parse_json(text)
    except ValueError as e:
        raise AIUnavailable("parse") from e
    change = d.get("change") if d.get("change") in CHANGES else "unclear"
    return {"change": change, "explanation": str(d.get("explanation") or ""),
            "advice": str(d.get("advice") or "").strip()}, model
