from collections import Counter
from datetime import datetime, timedelta

from flask import Blueprint, jsonify, render_template, request
from flask_login import current_user, login_required

from app.models import History

analytics_bp = Blueprint("analytics", __name__, url_prefix="/analytics")

GRADE_ORDER = ["A - Like new", "B - Minor wear", "C - Noticeable damage", "D - Unfit for sale"]
SEVERITY_ORDER = ["None", "Minor Visible Defect", "Moderate Physical Damage", "Severe Physical/Electric Damage"]


def _top(counter, limit=8):
    return [{"label": k, "value": v} for k, v in counter.most_common(limit)]


def _ordered(counter, order):
    return [{"label": k, "value": counter.get(k, 0)} for k in order]


def build_analytics(records, days):
    today = datetime.utcnow().date()
    start = today - timedelta(days=days - 1)
    labels = [(start + timedelta(days=i)).isoformat() for i in range(days)]
    index = {label: i for i, label in enumerate(labels)}
    good, defective = [0] * days, [0] * days
    score_sum, score_n = [0.0] * days, [0] * days

    defect_names, categories, risks, grades, actions, severities = (Counter() for _ in range(6))
    scores, confidences, agree_flags, cnn_ms, main_ms = [], [], [], [], []

    for r in records:
        day = index.get(r.created_at.date().isoformat())
        if day is None:
            continue
        a = r.analysis()
        if r.prediction == "Good":
            good[day] += 1
        else:
            defective[day] += 1
        confidences.append(r.confidence * 100)
        severities[r.defect_type] += 1
        if r.category:
            categories[r.category] += 1
        if r.recommended_action:
            actions[r.recommended_action] += 1
        for d in r.defects():
            name = str(d.get("defect", "")).strip().lower()
            if name:
                defect_names[name.capitalize()] += 1
        if isinstance(a.get("quality_score"), (int, float)):
            scores.append(a["quality_score"])
            score_sum[day] += a["quality_score"]
            score_n[day] += 1
        if a.get("risk_level"):
            risks[a["risk_level"]] += 1
        if a.get("condition_grade"):
            grades[a["condition_grade"]] += 1
        cc = a.get("cnn_check") or {}
        if cc.get("agrees") is not None:
            agree_flags.append(bool(cc["agrees"]))
        if isinstance(cc.get("ms"), (int, float)):
            cnn_ms.append(cc["ms"])
        if isinstance(a.get("main_ms"), (int, float)) and (a.get("source") or "").startswith("Gemini"):
            main_ms.append(a["main_ms"])

    total = sum(good) + sum(defective)
    avg = lambda xs: round(sum(xs) / len(xs), 1) if xs else None
    return {
        "success": True,
        "days": days,
        "kpis": {
            "total": total,
            "good": sum(good),
            "defective": sum(defective),
            "pass_rate": round(sum(good) / total * 100, 1) if total else None,
            "avg_quality": avg(scores),
            "avg_confidence": avg(confidences),
            "compared": len(agree_flags),
            "agree_rate": round(sum(agree_flags) / len(agree_flags) * 100, 1) if agree_flags else None,
            "avg_gemini_ms": avg(main_ms),
            "avg_cnn_ms": avg(cnn_ms),
        },
        "daily": {
            "labels": labels,
            "good": good,
            "defective": defective,
            "score": [round(score_sum[i] / score_n[i], 1) if score_n[i] else None for i in range(days)],
        },
        "defect_types": _top(defect_names),
        "categories": _top(categories),
        "severity": _ordered(severities, SEVERITY_ORDER),
        "risk": _ordered(risks, ["Low", "Medium", "High"]),
        "grades": _ordered(grades, GRADE_ORDER),
        "actions": _top(actions, 5),
    }


@analytics_bp.route("/")
@login_required
def analytics_page():
    return render_template("main/analytics.html")


@analytics_bp.route("/api/data")
@login_required
def api_data():
    days = request.args.get("days", 30, type=int)
    days = days if days in (7, 30, 90) else 30
    since = datetime.combine(datetime.utcnow().date() - timedelta(days=days - 1), datetime.min.time())
    records = (
        History.query.filter(History.user_id == current_user.id, History.created_at >= since)
        .order_by(History.created_at.asc())
        .all()
    )
    return jsonify(build_analytics(records, days))
