"""
Gemini vision inspector.

Sends the product photo to Google's Gemini API. Gemini identifies the product and
writes a full inspection report: profile (name, category, brand, colour, material,
key features), verdict, quality score and grade, inspection checklist, defects with
location / severity / impact, risk level, recommended action, next steps and a list of
things that could not be verified from the photo.

Settings live in .env:  GEMINI_API_KEY, GEMINI_MODEL, PREDICTOR_BACKEND.

SCOPE: only VISIBLE external physical/electrical damage (dents, scratches, cracks,
broken parts, burn marks). Internal circuitry and hidden connections cannot be judged.
"""
import base64
import io
import json

import requests
from flask import current_app, has_app_context
from PIL import Image

from config import Config

API_ROOT = "https://generativelanguage.googleapis.com/v1beta/models"
MAX_SIDE = 1280  # larger photos are shrunk before upload (faster, cheaper)

SEVERITIES = ["None", "Minor Visible Defect", "Moderate Physical Damage", "Severe Physical/Electric Damage"]
DEFECT_SEVERITIES = ["Minor", "Moderate", "Severe"]
IMPACTS = ["Cosmetic", "Functional", "Safety"]
CHECK_STATUSES = ["Pass", "Warning", "Fail"]
RISK_LEVELS = ["Low", "Medium", "High"]
GRADES = ["A - Like new", "B - Minor wear", "C - Noticeable damage", "D - Unfit for sale"]
CATEGORIES = [
    "Electronics", "Home appliance", "Packaged food or drink", "Clothing or footwear", "Furniture",
    "Toy or game", "Cosmetics or personal care", "Tools or hardware", "Stationery or books", "Other",
]
ACTIONS = [
    "Pass - ready for sale",
    "Sell at discount / open-box",
    "Return to supplier",
    "Reject / dispose",
    "Re-inspect manually",
]
_ACTION_BY_SEVERITY = {
    "Minor Visible Defect": "Sell at discount / open-box",
    "Moderate Physical Damage": "Return to supplier",
    "Severe Physical/Electric Damage": "Reject / dispose",
}
_GRADE_BY_SEVERITY = {
    "Minor Visible Defect": GRADES[1],
    "Moderate Physical Damage": GRADES[2],
    "Severe Physical/Electric Damage": GRADES[3],
}

PROMPT = (
    "You are a senior quality-control inspector for a retail store. Study this photo of a physical product and "
    "write a complete inspection report. Base every statement ONLY on what is visible in the photo. If something "
    "cannot be seen, say 'Not visible' or list it under not_verified. Never invent model numbers, specs or text.\n"
    "PROFILE\n"
    "- object_name: short, specific, e.g. 'Wireless computer mouse', never just 'object'.\n"
    "- category: the closest option. brand: only a brand or logo you can actually read, else 'Not visible'.\n"
    "- color: main colours. material: the visible or most likely material (plastic, glass, metal, cardboard, fabric...).\n"
    "- description: two sentences on what the product is and what it is used for.\n"
    "- key_features: up to 5 short features or readable details (printed specs, ports, buttons, labels, capacity).\n"
    "VERDICT\n"
    "- Judge ONLY visible external physical or electrical damage: dents, scratches, cracks, chips, broken or missing "
    "parts, torn or crushed packaging, burn marks, melted areas, exposed or frayed wires, corrosion, stains that "
    "indicate damage. Reflections, shadows, labels and printed designs are NOT defects.\n"
    "- prediction: 'Defective' only if you can point to visible damage; otherwise 'Good'.\n"
    "- confidence: certainty in that verdict, 0.0 to 1.0.\n"
    "- quality_score: 0 to 100 overall retail condition. 90-100 like new, 70-89 minor wear but sellable, "
    "40-69 noticeable damage, 0-39 unfit for sale.\n"
    "- condition_grade: A - Like new, B - Minor wear, C - Noticeable damage, D - Unfit for sale.\n"
    "- defect_type: overall severity ('None' when Good).\n"
    "- defects: one entry per visible problem: what it is, where on the product, severity (Minor/Moderate/Severe) "
    "and impact (Cosmetic = looks only, Functional = may stop it working properly, Safety = could hurt someone). "
    "box: [ymin, xmin, ymax, xmax] tightly around that damage, each from 0 to 1000 relative to the whole image "
    "(0,0 is the top-left corner). Empty list when Good.\n"
    "INSPECTION CHECKLIST\n"
    "- checks: 3 to 6 areas relevant to THIS product (for example surface finish, shape and structure, screen or "
    "glass, buttons and ports, cables and connectors, packaging and seals, labels and printing, cleanliness). "
    "Each gets status Pass, Warning or Fail and a short note on what you saw.\n"
    "DECISION\n"
    "- risk_level: Low, Medium or High for the customer or store if sold as is. risk_note: one sentence why.\n"
    "- explanation: two or three sentences summarising what you checked and found.\n"
    "- recommended_action: the sensible next step for a store.\n"
    "- next_steps: 2 to 4 short practical actions (for example 'Test the left button click', 'Photograph the back panel').\n"
    "- not_verified: up to 4 things this photo cannot show (hidden sides, internal parts, whether it powers on).\n"
    "- is_product_photo: false if the image does not show a product you can inspect (blank, too blurry, a person, a landscape)."
)

_STR = {"type": "STRING"}
SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "is_product_photo": {"type": "BOOLEAN"},
        "object_name": _STR,
        "category": {"type": "STRING", "enum": CATEGORIES},
        "brand": _STR,
        "color": _STR,
        "material": _STR,
        "description": _STR,
        "key_features": {"type": "ARRAY", "items": _STR},
        "prediction": {"type": "STRING", "enum": ["Good", "Defective"]},
        "confidence": {"type": "NUMBER"},
        "quality_score": {"type": "INTEGER"},
        "condition_grade": {"type": "STRING", "enum": GRADES},
        "defect_type": {"type": "STRING", "enum": SEVERITIES},
        "defects": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "defect": _STR,
                    "location": _STR,
                    "severity": {"type": "STRING", "enum": DEFECT_SEVERITIES},
                    "impact": {"type": "STRING", "enum": IMPACTS},
                    "box": {"type": "ARRAY", "items": {"type": "INTEGER"}},
                },
                "required": ["defect", "location", "severity", "impact", "box"],
            },
        },
        "checks": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "area": _STR,
                    "status": {"type": "STRING", "enum": CHECK_STATUSES},
                    "note": _STR,
                },
                "required": ["area", "status", "note"],
            },
        },
        "risk_level": {"type": "STRING", "enum": RISK_LEVELS},
        "risk_note": _STR,
        "explanation": _STR,
        "recommended_action": {"type": "STRING", "enum": ACTIONS},
        "next_steps": {"type": "ARRAY", "items": _STR},
        "not_verified": {"type": "ARRAY", "items": _STR},
    },
    "required": [
        "is_product_photo", "object_name", "category", "brand", "color", "material", "description",
        "key_features", "prediction", "confidence", "quality_score", "condition_grade", "defect_type",
        "defects", "checks", "risk_level", "risk_note", "explanation", "recommended_action",
        "next_steps", "not_verified",
    ],
}


class GeminiError(Exception):
    """A problem talking to Gemini. The message is safe to show to the user."""


def _setting(name, default=""):
    if has_app_context():
        return current_app.config.get(name, default)
    return getattr(Config, name, default)


def _text(value, limit):
    return str(value or "").strip()[:limit]


def _text_list(value, limit_items, limit_chars):
    if not isinstance(value, list):
        return []
    items = [_text(v, limit_chars) for v in value]
    return [v for v in items if v][:limit_items]


def _encode_image(image_path):
    with Image.open(image_path) as img:
        img = img.convert("RGB")
        img.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=90)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _api_error_message(response):
    try:
        detail = response.json().get("error", {}).get("message", "")
    except ValueError:
        detail = ""
    code = response.status_code
    low = detail.lower()
    if code in (400, 401, 403) and ("api key" in low or "api_key" in low or code in (401, 403)):
        return "Gemini rejected the API key. Check GEMINI_API_KEY in the .env file and restart the app."
    if code == 404:
        return "Gemini could not find that model. Change GEMINI_MODEL in .env (run `python list_models.py` to see valid names)."
    if code == 429:
        return "Gemini rate limit or quota reached. Wait a minute and try again, or check your quota in Google AI Studio."
    if code >= 500:
        return "Gemini is temporarily unavailable. Try again in a moment."
    return f"Gemini returned an error ({code}). {detail[:200]}".strip()


def _clean_box(raw):
    """[ymin, xmin, ymax, xmax] on a 0-1000 scale, or None when missing or nonsense."""
    try:
        ymin, xmin, ymax, xmax = [min(max(float(v), 0.0), 1000.0) for v in raw]
    except (TypeError, ValueError):
        return None
    if ymax - ymin < 10 or xmax - xmin < 10:
        return None
    return [round(ymin), round(xmin), round(ymax), round(xmax)]


def _clean_defects(raw, prediction):
    if prediction == "Good" or not isinstance(raw, list):
        return []
    defects = []
    for item in raw[:8]:
        if not isinstance(item, dict):
            continue
        name = _text(item.get("defect"), 80)
        if not name:
            continue
        defects.append({
            "defect": name,
            "location": _text(item.get("location"), 80),
            "severity": item.get("severity") if item.get("severity") in DEFECT_SEVERITIES else "Minor",
            "impact": item.get("impact") if item.get("impact") in IMPACTS else "Cosmetic",
            "box": _clean_box(item.get("box")),
        })
    return defects


def _clean_checks(raw):
    if not isinstance(raw, list):
        return []
    checks = []
    for item in raw[:8]:
        if not isinstance(item, dict):
            continue
        area = _text(item.get("area"), 60)
        if not area:
            continue
        status = item.get("status") if item.get("status") in CHECK_STATUSES else "Pass"
        checks.append({"area": area, "status": status, "note": _text(item.get("note"), 160)})
    return checks


def predict(image_path):
    """Return the same dict shape as the local CNN, plus the Gemini details and an 'analysis' dict."""
    api_key = _setting("GEMINI_API_KEY", "")
    model = _setting("GEMINI_MODEL", "gemini-2.5-flash")
    timeout = _setting("GEMINI_TIMEOUT", 90)
    if not api_key:
        raise GeminiError("No Gemini API key set. Add GEMINI_API_KEY to the .env file and restart the app.")

    body = {
        "contents": [{
            "parts": [
                {"text": PROMPT},
                {"inline_data": {"mime_type": "image/jpeg", "data": _encode_image(image_path)}},
            ]
        }],
        "generationConfig": {
            "temperature": 0,
            "responseMimeType": "application/json",
            "responseSchema": SCHEMA,
        },
    }

    try:
        response = requests.post(
            f"{API_ROOT}/{model}:generateContent",
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            json=body,
            timeout=timeout,
        )
    except requests.exceptions.Timeout:
        raise GeminiError("Gemini took too long to answer. Try again.")
    except requests.exceptions.RequestException:
        raise GeminiError("Could not reach Gemini. Check your internet connection.")

    if response.status_code != 200:
        raise GeminiError(_api_error_message(response))

    try:
        data = response.json()
        block = (data.get("promptFeedback") or {}).get("blockReason")
        if block:
            raise GeminiError("Gemini declined to analyze this image.")
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        out = json.loads(text)
    except GeminiError:
        raise
    except (KeyError, IndexError, TypeError, ValueError):
        raise GeminiError("Gemini returned an answer the app could not read. Try again.")

    if not isinstance(out, dict):
        raise GeminiError("Gemini returned an answer the app could not read. Try again.")
    if not out.get("is_product_photo", True):
        raise GeminiError("This does not look like a clear product photo. Upload a well-lit photo of the product.")

    # ---- verdict ----
    prediction = "Defective" if str(out.get("prediction", "")).lower() == "defective" else "Good"
    try:
        confidence = float(out.get("confidence", 0.0))
    except (TypeError, ValueError):
        confidence = 0.0
    confidence = min(max(confidence, 0.0), 1.0)
    defective = confidence if prediction == "Defective" else 1.0 - confidence

    defect_type = out.get("defect_type") if out.get("defect_type") in SEVERITIES else "Minor Visible Defect"
    if prediction == "Good":
        defect_type = "None"
    elif defect_type == "None":
        defect_type = "Minor Visible Defect"

    defects = _clean_defects(out.get("defects"), prediction)

    # ---- score and grade must agree with the verdict ----
    try:
        score = int(round(float(out.get("quality_score", 0))))
    except (TypeError, ValueError):
        score = 85 if prediction == "Good" else 45
    score = min(max(score, 0), 100)
    grade = out.get("condition_grade") if out.get("condition_grade") in GRADES else ""
    if prediction == "Good":
        score = max(score, 70)
        if grade not in (GRADES[0], GRADES[1]):
            grade = GRADES[0] if score >= 90 else GRADES[1]
    else:
        score = min(score, 69)
        if defect_type == "Severe Physical/Electric Damage":
            score = min(score, 39)
        if grade in ("", GRADES[0]):
            grade = _GRADE_BY_SEVERITY[defect_type]

    # ---- risk and action ----
    risk = out.get("risk_level") if out.get("risk_level") in RISK_LEVELS else "Low"
    if prediction == "Good":
        risk = "Low" if risk == "High" else risk
    else:
        if any(d["impact"] == "Safety" for d in defects):
            risk = "High"
        elif defect_type == "Severe Physical/Electric Damage" and risk == "Low":
            risk = "Medium"

    action = out.get("recommended_action") if out.get("recommended_action") in ACTIONS else ""
    if prediction == "Good":
        action = action if action == "Re-inspect manually" else ACTIONS[0]
    elif not action or action == ACTIONS[0]:
        action = _ACTION_BY_SEVERITY[defect_type]

    category = out.get("category") if out.get("category") in CATEGORIES else "Other"

    analysis = {
        "description": _text(out.get("description"), 500),
        "color": _text(out.get("color"), 80) or "Not visible",
        "material": _text(out.get("material"), 80) or "Not visible",
        "key_features": _text_list(out.get("key_features"), 6, 90),
        "quality_score": score,
        "condition_grade": grade,
        "checks": _clean_checks(out.get("checks")),
        "risk_level": risk,
        "risk_note": _text(out.get("risk_note"), 200),
        "next_steps": _text_list(out.get("next_steps"), 4, 140),
        "not_verified": _text_list(out.get("not_verified"), 4, 140),
        "source": f"Gemini ({model})",
    }

    return {
        "prediction": prediction,
        "confidence": confidence,
        "defect_type": defect_type,
        "good_score": round((1.0 - defective) * 100, 2),
        "defective_score": round(defective * 100, 2),
        "object_name": _text(out.get("object_name"), 120),
        "category": category,
        "brand": _text(out.get("brand"), 120) or "Not visible",
        "defects": defects,
        "explanation": _text(out.get("explanation"), 800),
        "recommended_action": action,
        "analysis": analysis,
        "source": analysis["source"],
    }
