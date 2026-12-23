import json
import os
import time
import uuid

from flask import Blueprint, current_app, jsonify, render_template, request, url_for
from flask_login import current_user, login_required
from PIL import Image
from werkzeug.utils import secure_filename

from app import db
from app.models import History
from app.services.gemini_service import GeminiError
from app.services.predictor import QualityPredictor

product_bp = Blueprint("product", __name__, url_prefix="/product")


def _extension(filename):
    if "." not in filename:
        return ""
    return filename.rsplit(".", 1)[1].lower()


def _cnn_check(filepath, stored_filename, result, backend, main_ms):
    """Local CNN verdict and Grad-CAM heatmap. Never raises: it is a bonus, not required."""
    cfg = current_app.config
    if backend != "cnn" and not cfg.get("COMPARE_WITH_CNN", True):
        return None
    if not os.path.exists(cfg["MODEL_PATH"]):
        return None
    cam_name = f"{os.path.splitext(stored_filename)[0]}_cam.jpg"
    cam_path = os.path.join(cfg["UPLOAD_FOLDER"], cam_name)
    try:
        check = QualityPredictor.cnn_check(
            filepath, cam_path, precomputed=result if backend == "cnn" else None
        )
    except Exception:
        current_app.logger.exception("CNN check failed")
        return None
    if backend == "cnn":
        check["ms"] = main_ms
        check["agrees"] = None
    else:
        check["agrees"] = check["prediction"] == result["prediction"]
    return check


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


@product_bp.route("/predict")
@login_required
def predict_page():
    stats = History.stats_for(current_user.id)
    recent = (
        History.query.filter_by(user_id=current_user.id)
        .order_by(History.created_at.desc())
        .limit(5)
        .all()
    )
    return render_template("main/predict.html", stats=stats, recent=recent)


@product_bp.route("/api/predict", methods=["POST"])
@login_required
def api_predict():
    file = request.files.get("image")
    if file is None or not file.filename:
        return jsonify(success=False, error="Choose an image to analyze."), 400

    allowed = current_app.config["ALLOWED_EXTENSIONS"]
    ext = _extension(file.filename)
    if ext not in allowed:
        return jsonify(
            success=False,
            error="Unsupported file type. Use " + ", ".join(sorted(allowed)).upper() + ".",
        ), 400

    original_filename = secure_filename(file.filename) or f"upload.{ext}"
    stored_filename = f"{uuid.uuid4().hex}.{ext}"
    filepath = os.path.join(current_app.config["UPLOAD_FOLDER"], stored_filename)
    file.save(filepath)

    try:  # make sure the upload really is an image
        with Image.open(filepath) as img:
            img.verify()
    except Exception:
        _remove(filepath)
        return jsonify(success=False, error="That file is not a readable image."), 400


    started = time.perf_counter()
    try:
        result = QualityPredictor.predict(filepath)
    except GeminiError as exc:
        _remove(filepath)
        return jsonify(success=False, error=str(exc)), 502
    except FileNotFoundError as exc:
        _remove(filepath)
        return jsonify(success=False, error=str(exc)), 500
    except Exception:
        current_app.logger.exception("Prediction failed")
        _remove(filepath)
        return jsonify(success=False, error="The image could not be analyzed. Try a different image."), 500

    detected_name = (result.get("object_name") or "").strip()[:120]
    product_name = detected_name or "Unspecified"  # the name comes from the AI, nothing is typed by the user
    defects = result.get("defects") or []
    analysis = dict(result.get("analysis") or {})
    main_ms = int(round((time.perf_counter() - started) * 1000))
    analysis["main_ms"] = main_ms
    analysis.setdefault("source", result.get("source", ""))
    backend = current_app.config.get("PREDICTOR_BACKEND", "gemini")
    cnn_check = _cnn_check(filepath, stored_filename, result, backend, main_ms)
    if cnn_check:
        analysis["cnn_check"] = cnn_check

    record = History(
        user_id=current_user.id,
        filename=stored_filename,
        original_filename=original_filename,
        prediction=result["prediction"],
        confidence=result["confidence"],
        defect_type=result["defect_type"],
        product_name=product_name,
        object_name=detected_name or None,
        category=result.get("category") or None,
        brand=result.get("brand") or None,
        explanation=result.get("explanation") or None,
        defects_json=json.dumps(defects),
        recommended_action=result.get("recommended_action") or None,
        analysis_json=json.dumps(analysis),
    )
    db.session.add(record)
    db.session.commit()

    payload = record.to_dict()
    payload.update(
        {
            "confidence": round(result["confidence"] * 100, 2),  # percent, as before
            "good_score": result["good_score"],
            "defective_score": result["defective_score"],
            "source": result.get("source", ""),
        }
    )
    return jsonify(success=True, result=payload)
