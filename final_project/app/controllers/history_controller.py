import csv
import io
import os

from flask import Blueprint, Response, abort, current_app, jsonify, render_template, request
from flask_login import current_user, login_required

from app import db
from app.models import History
from app.services.reports_service import build_pdf

history_bp = Blueprint("history", __name__, url_prefix="/history")


def _remove_file(name):
    if not name:
        return
    try:
        os.remove(os.path.join(current_app.config["UPLOAD_FOLDER"], name))
    except OSError:
        pass


def _pdf_response(records, filename):
    items = [r.to_dict() for r in records]
    data = build_pdf(items, current_app.config["UPLOAD_FOLDER"], current_user.username)
    return Response(
        data,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@history_bp.route("/")
@login_required
def history_page():
    return render_template("main/history.html")


@history_bp.route("/api/list")
@login_required
def api_list():
    page = max(request.args.get("page", 1, type=int), 1)
    per_page = min(max(request.args.get("per_page", 12, type=int), 1), 50)
    prediction = (request.args.get("prediction") or "").strip().lower()

    query = History.query.filter_by(user_id=current_user.id)
    if prediction == "good":
        query = query.filter_by(prediction="Good")
    elif prediction == "defective":
        query = query.filter_by(prediction="Defective")

    pagination = query.order_by(History.created_at.desc(), History.id.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    return jsonify(
        success=True,
        items=[item.to_dict() for item in pagination.items],
        total=pagination.total,
        pages=pagination.pages,
        current_page=pagination.page,
    )


@history_bp.route("/api/delete/<int:history_id>", methods=["DELETE"])
@login_required
def api_delete(history_id):
    record = db.session.get(History, history_id)
    if record is None or record.user_id != current_user.id:
        return jsonify(success=False, error="Record not found."), 404

    files = [record.filename, (record.analysis().get("cnn_check") or {}).get("heatmap_file")]
    db.session.delete(record)
    db.session.commit()
    for name in files:
        _remove_file(name)
    return jsonify(success=True)


@history_bp.route("/api/stats")
@login_required
def api_stats():
    return jsonify(History.stats_for(current_user.id))


@history_bp.route("/report/<int:history_id>.pdf")
@login_required
def report_one(history_id):
    record = db.session.get(History, history_id)
    if record is None or record.user_id != current_user.id:
        abort(404)
    return _pdf_response([record], f"retailqc-inspection-{record.id}.pdf")


@history_bp.route("/report.pdf")
@login_required
def report_many():
    ids = []
    for part in (request.args.get("ids") or "").split(","):
        if part.strip().isdigit():
            ids.append(int(part))
    ids = ids[:50]
    records = (
        History.query.filter(History.user_id == current_user.id, History.id.in_(ids))
        .order_by(History.created_at.asc(), History.id.asc())
        .all()
        if ids
        else []
    )
    if not records:
        abort(404)
    return _pdf_response(records, "retailqc-batch-report.pdf")


@history_bp.route("/export.csv")
@login_required
def export_csv():
    prediction = (request.args.get("prediction") or "").strip().lower()
    query = History.query.filter_by(user_id=current_user.id)
    if prediction == "good":
        query = query.filter_by(prediction="Good")
    elif prediction == "defective":
        query = query.filter_by(prediction="Defective")

    out = io.StringIO()
    out.write("\ufeff")  # lets Excel open the file with the right encoding
    writer = csv.writer(out)
    writer.writerow([
        "id", "date_utc", "product", "category", "brand", "verdict", "confidence_percent", "quality_score",
        "grade", "severity", "defects", "risk", "recommended_action", "cnn_verdict", "models_agree", "explanation",
    ])
    for r in query.order_by(History.created_at.desc()).all():
        a = r.analysis()
        cc = a.get("cnn_check") or {}
        agrees = cc.get("agrees")
        writer.writerow([
            r.id, r.created_at.strftime("%Y-%m-%d %H:%M:%S"), r.product_name, r.category or "", r.brand or "",
            r.prediction, round(r.confidence * 100, 1), a.get("quality_score", ""), a.get("condition_grade", ""),
            r.defect_type, "; ".join(f"{d.get('defect')} ({d.get('location')}, {d.get('severity')})" for d in r.defects()),
            a.get("risk_level", ""), r.recommended_action or "", cc.get("prediction", ""),
            "" if agrees is None else ("yes" if agrees else "no"), r.explanation or "",
        ])
    return Response(
        out.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": 'attachment; filename="retailqc-history.csv"'},
    )
