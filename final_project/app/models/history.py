import json
from datetime import datetime

from flask import url_for

from app import db


def analysis_with_urls(analysis):
    """Copy of the analysis dict with a ready-to-use heatmap_url next to the heatmap file name."""
    data = dict(analysis or {})
    check = data.get("cnn_check")
    if isinstance(check, dict) and check.get("heatmap_file"):
        check = dict(check)
        check["heatmap_url"] = url_for("static", filename=f"uploads/{check['heatmap_file']}")
        data["cnn_check"] = check
    return data


class History(db.Model):
    __tablename__ = "histories"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    filename = db.Column(db.String(255), nullable=False)           # unique name stored on disk
    original_filename = db.Column(db.String(255), nullable=False)  # secure_filename of the upload
    prediction = db.Column(db.String(16), nullable=False)          # 'Good' | 'Defective'
    confidence = db.Column(db.Float, nullable=False)               # 0..1
    defect_type = db.Column(db.String(64), nullable=False, default="None")
    product_name = db.Column(db.String(120), default="Unspecified")
    notes = db.Column(db.Text)
    # Details detected by Gemini (empty when the local CNN judged the photo)
    object_name = db.Column(db.String(120))
    category = db.Column(db.String(64))
    brand = db.Column(db.String(120))
    explanation = db.Column(db.Text)
    defects_json = db.Column(db.Text)            # JSON list of {defect, location, severity}
    recommended_action = db.Column(db.String(64))
    analysis_json = db.Column(db.Text)           # JSON: profile, score, grade, checklist, risk, next steps
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)

    def defects(self):
        try:
            data = json.loads(self.defects_json) if self.defects_json else []
        except ValueError:
            data = []
        return data if isinstance(data, list) else []

    def analysis(self):
        try:
            data = json.loads(self.analysis_json) if self.analysis_json else {}
        except ValueError:
            data = {}
        return data if isinstance(data, dict) else {}

    def to_dict(self):
        return {
            "id": self.id,
            "filename": self.filename,
            "original_filename": self.original_filename,
            "image_url": url_for("static", filename=f"uploads/{self.filename}"),
            "prediction": self.prediction,
            "confidence": self.confidence,
            "confidence_percent": round(self.confidence * 100, 2),
            "defect_type": self.defect_type,
            "product_name": self.product_name or "Unspecified",
            "notes": self.notes or "",
            "object_name": self.object_name or "",
            "category": self.category or "",
            "brand": self.brand or "",
            "explanation": self.explanation or "",
            "defects": self.defects(),
            "recommended_action": self.recommended_action or "",
            "analysis": analysis_with_urls(self.analysis()),
            # Stored as naive UTC; the trailing Z lets the browser convert to local time.
            "created_at": self.created_at.isoformat() + "Z",
        }

    @classmethod
    def stats_for(cls, user_id):
        """Totals for one user. accuracy_rate is the share of items judged Good (pass rate)."""
        base = cls.query.filter_by(user_id=user_id)
        total = base.count()
        good = base.filter_by(prediction="Good").count()
        defective = total - good
        rate = round(good / total * 100, 1) if total else 0.0
        return {"total": total, "good": good, "defective": defective, "accuracy_rate": rate}

    def __repr__(self):
        return f"<History {self.id} {self.prediction} {self.confidence:.2f}>"
