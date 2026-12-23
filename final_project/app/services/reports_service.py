"""Build printable PDF inspection reports (one item, or a batch with a summary page)."""
import io
import os
from datetime import datetime
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (BaseDocTemplate, Frame, Image as RLImage, KeepTogether, PageBreak,
                                PageTemplate, Paragraph, Spacer, Table, TableStyle)

INK = colors.HexColor("#0c2530")
ACCENT = colors.HexColor("#ffc83d")
GOOD = colors.HexColor("#15803d")
BAD = colors.HexColor("#dc2626")
WARN = colors.HexColor("#b45309")
MUTED = colors.HexColor("#5b6b78")
LINE = colors.HexColor("#d5dde3")
PANEL = colors.HexColor("#f2f5f7")
SEV_COLOR = {"Minor": (245, 158, 11), "Moderate": (234, 88, 12), "Severe": (220, 38, 38)}
CONTENT_W = 180 * mm


def _t(value):
    """Make text safe for the built-in PDF fonts and for reportlab's mini-markup."""
    text = str(value if value is not None else "")
    text = text.encode("cp1252", "replace").decode("cp1252")
    return escape(text)


def _styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("t", parent=base["Title"], fontName="Helvetica-Bold", fontSize=20, leading=24,
                                alignment=0, textColor=INK, spaceAfter=2),
        "h2": ParagraphStyle("h2", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=12.5, leading=15,
                             textColor=INK, spaceBefore=12, spaceAfter=5),
        "body": ParagraphStyle("b", parent=base["BodyText"], fontName="Helvetica", fontSize=9.5, leading=13.5),
        "small": ParagraphStyle("s", parent=base["BodyText"], fontName="Helvetica", fontSize=8, leading=11, textColor=MUTED),
        "cell": ParagraphStyle("c", parent=base["BodyText"], fontName="Helvetica", fontSize=8.8, leading=11.5),
        "cellb": ParagraphStyle("cb", parent=base["BodyText"], fontName="Helvetica-Bold", fontSize=8.8, leading=11.5),
        "verdict": ParagraphStyle("v", parent=base["BodyText"], fontName="Helvetica-Bold", fontSize=22, leading=26),
    }


def _annotated_image(path, defects, max_side=1000):
    """Photo with numbered defect boxes drawn on it. Returns (BytesIO, width_px, height_px)."""
    with Image.open(path) as im:
        im = im.convert("RGB")
        im.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    w, h = im.size
    draw = ImageDraw.Draw(im)
    for i, d in enumerate(defects or [], start=1):
        box = d.get("box")
        if not box:
            continue
        ymin, xmin, ymax, xmax = box
        x0, y0, x1, y1 = xmin / 1000 * w, ymin / 1000 * h, xmax / 1000 * w, ymax / 1000 * h
        color = SEV_COLOR.get(d.get("severity"), (220, 38, 38))
        draw.rectangle([x0, y0, x1, y1], outline=color, width=max(3, w // 220))
        r = max(11, w // 60)
        draw.ellipse([x0 - 2, y0 - 2, x0 - 2 + 2 * r, y0 - 2 + 2 * r], fill=color)
        draw.text((x0 - 2 + r - 3 * len(str(i)), y0 - 2 + r - 6), str(i), fill=(255, 255, 255))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    buf.seek(0)
    return buf, w, h


def _fit_image(buf, w, h, max_w, max_h):
    scale = min(max_w / w, max_h / h)
    return RLImage(buf, width=w * scale, height=h * scale)


def _kv_table(rows, st):
    data = [[Paragraph(_t(k), st["small"]), Paragraph(_t(v), st["cellb"])] for k, v in rows if v]
    if not data:
        return Spacer(1, 0)
    t = Table(data, colWidths=[34 * mm, None])
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
    ]))
    return t


def _grid(data, widths, header=True, extra=None):
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), PANEL)]
    t.setStyle(TableStyle(style + (extra or [])))
    return t


def _item_flow(item, upload_dir, st):
    a = item.get("analysis") or {}
    defects = item.get("defects") or []
    good = item.get("prediction") == "Good"
    vcolor = GOOD if good else BAD
    flow = []

    name = item.get("product_name") or "Unspecified product"
    when = item.get("created_at", "")[:16].replace("T", " ")
    flow += [Paragraph(_t(name), st["title"]),
             Paragraph(_t(f"Inspection #{item.get('id', '')} on {when} UTC"), st["small"]), Spacer(1, 6)]

    # photo + verdict panel
    path = os.path.join(upload_dir, item.get("filename", ""))
    left = Spacer(1, 0)
    if os.path.exists(path):
        buf, w, h = _annotated_image(path, defects)
        left = _fit_image(buf, w, h, 95 * mm, 75 * mm)
    conf = item.get("confidence_percent", round(float(item.get("confidence", 0)) * 100, 1))
    verdict_rows = [
        [Paragraph(f'<font color="{vcolor.hexval()}">{"GOOD" if good else "DEFECTIVE"}</font>', st["verdict"])],
        [Paragraph(_t(f"Confidence {conf:.1f}%"), st["cellb"])],
    ]
    if isinstance(a.get("quality_score"), (int, float)):
        verdict_rows.append([Paragraph(_t(f"Quality score {a['quality_score']} / 100"), st["cellb"])])
    for label, val in (("Grade", a.get("condition_grade")), ("Severity", item.get("defect_type")),
                       ("Risk", (a.get("risk_level") or "") + (" risk" if a.get("risk_level") else "")),
                       ("Action", item.get("recommended_action"))):
        if val:
            verdict_rows.append([Paragraph(f'<font color="#5b6b78">{label}</font><br/>{_t(val)}', st["cell"])])
    right = Table(verdict_rows, colWidths=[78 * mm])
    right.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 1, vcolor), ("BACKGROUND", (0, 0), (-1, -1), PANEL),
                               ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 3),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    top = Table([[left, right]], colWidths=[100 * mm, 80 * mm])
    top.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    flow += [top]

    # profile
    flow += [Paragraph("Product profile", st["h2"]), _kv_table([
        ("Detected object", item.get("object_name")), ("Category", item.get("category")), ("Brand", item.get("brand")),
        ("Color", a.get("color")), ("Material", a.get("material")),
        ("Key features", ", ".join(a.get("key_features") or [])),
    ], st)]
    if a.get("description") or item.get("explanation"):
        flow.append(Paragraph("Overview", st["h2"]))
        if a.get("description"):
            flow.append(Paragraph(_t(a["description"]), st["body"]))
        if item.get("explanation"):
            flow += [Spacer(1, 3), Paragraph(_t(item["explanation"]), st["body"])]

    # checklist
    if a.get("checks"):
        rows = [[Paragraph("Area", st["cellb"]), Paragraph("Status", st["cellb"]), Paragraph("Notes", st["cellb"])]]
        extra = []
        for i, c in enumerate(a["checks"], start=1):
            col = {"Pass": GOOD, "Warning": WARN, "Fail": BAD}.get(c.get("status"), MUTED)
            rows.append([Paragraph(_t(c.get("area")), st["cell"]),
                         Paragraph(f'<font color="{col.hexval()}"><b>{_t(c.get("status"))}</b></font>', st["cell"]),
                         Paragraph(_t(c.get("note")), st["cell"])])
        flow += [Paragraph("Inspection checklist", st["h2"]), _grid(rows, [45 * mm, 22 * mm, None], extra=extra)]

    # defects
    flow.append(Paragraph("Defects found", st["h2"]))
    if defects:
        rows = [[Paragraph(x, st["cellb"]) for x in ("#", "Defect", "Location", "Severity", "Impact")]]
        for i, d in enumerate(defects, start=1):
            rows.append([Paragraph(str(i), st["cell"]), Paragraph(_t(d.get("defect")), st["cell"]),
                         Paragraph(_t(d.get("location")), st["cell"]), Paragraph(_t(d.get("severity")), st["cell"]),
                         Paragraph(_t(d.get("impact")), st["cell"])])
        flow.append(_grid(rows, [8 * mm, 58 * mm, 52 * mm, 25 * mm, None]))
    else:
        flow.append(Paragraph("No visible defects were found." if good else "No individual defects were listed.", st["body"]))

    # risk + next steps
    if a.get("risk_note"):
        flow += [Paragraph("Risk", st["h2"]), Paragraph(_t(a["risk_note"]), st["body"])]
    if a.get("next_steps"):
        flow.append(Paragraph("Next steps", st["h2"]))
        flow += [Paragraph(_t(f"{i}. {s}"), st["body"]) for i, s in enumerate(a["next_steps"], start=1)]

    # model comparison
    cc = a.get("cnn_check")
    if cc:
        flow.append(Paragraph("Second opinion from the local CNN", st["h2"]))
        agree = cc.get("agrees")
        line = (f"CNN verdict: {cc.get('prediction')} ({cc.get('confidence')}% confidence)."
                + (" Both models agree." if agree is True else " The models disagree, so review this item by hand." if agree is False else ""))
        flow.append(Paragraph(_t(line), st["body"]))
        cam = os.path.join(upload_dir, cc.get("heatmap_file") or "")
        if cc.get("heatmap_file") and os.path.exists(cam):
            with Image.open(cam) as im:
                w, h = im.size
            flow += [Spacer(1, 4), _fit_image(open(cam, "rb"), w, h, 80 * mm, 60 * mm),
                     Paragraph("Grad-CAM heatmap: warm colors mark regions that pushed the CNN toward Defective.", st["small"])]

    if a.get("not_verified"):
        flow.append(Paragraph("What this photo cannot show", st["h2"]))
        flow += [Paragraph(_t("- " + s), st["body"]) for s in a["not_verified"]]
    flow += [Spacer(1, 8), Paragraph(
        "This analysis covers visible external physical or electrical damage only. It does not inspect internal "
        "circuitry or connections, and a Good verdict is not a guarantee that the product works.", st["small"])]
    return flow


def _summary_flow(items, upload_dir, st, username):
    good = sum(1 for i in items if i.get("prediction") == "Good")
    scores = [i["analysis"]["quality_score"] for i in items
              if isinstance((i.get("analysis") or {}).get("quality_score"), (int, float))]
    flow = [Paragraph("Batch inspection summary", st["title"]),
            Paragraph(_t(f"{len(items)} products inspected for {username}"), st["small"]), Spacer(1, 8)]
    stats = [[Paragraph(f"<b>{len(items)}</b><br/>Inspected", st["cell"]), Paragraph(f"<b>{good}</b><br/>Good", st["cell"]),
              Paragraph(f"<b>{len(items) - good}</b><br/>Defective", st["cell"]),
              Paragraph(f"<b>{(good / len(items) * 100):.0f}%</b><br/>Pass rate", st["cell"]),
              Paragraph(f"<b>{(sum(scores) / len(scores)):.0f}</b><br/>Avg score" if scores else "<b>n/a</b><br/>Avg score", st["cell"])]]
    t = Table(stats, colWidths=[36 * mm] * 5)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), PANEL), ("BOX", (0, 0), (-1, -1), 0.6, LINE),
                           ("INNERGRID", (0, 0), (-1, -1), 0.4, LINE), ("TOPPADDING", (0, 0), (-1, -1), 8),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 8), ("LEFTPADDING", (0, 0), (-1, -1), 10)]))
    flow += [t, Spacer(1, 12)]

    rows = [[Paragraph(x, st["cellb"]) for x in ("Photo", "Product", "Verdict", "Score", "Grade", "Action")]]
    for it in items:
        a = it.get("analysis") or {}
        path = os.path.join(upload_dir, it.get("filename", ""))
        thumb = Spacer(1, 0)
        if os.path.exists(path):
            buf, w, h = _annotated_image(path, [], max_side=240)
            thumb = _fit_image(buf, w, h, 22 * mm, 16 * mm)
        ok = it.get("prediction") == "Good"
        rows.append([thumb, Paragraph(_t(it.get("product_name")), st["cell"]),
                     Paragraph(f'<font color="{(GOOD if ok else BAD).hexval()}"><b>{"Good" if ok else "Defective"}</b></font>', st["cell"]),
                     Paragraph(_t(a.get("quality_score", "")), st["cell"]), Paragraph(_t(a.get("condition_grade", "")), st["cell"]),
                     Paragraph(_t(it.get("recommended_action", "")), st["cell"])])
    flow.append(_grid(rows, [26 * mm, 48 * mm, 22 * mm, 14 * mm, 28 * mm, None]))
    return flow


def build_pdf(items, upload_dir, username="user"):
    """items: list of History.to_dict() dicts. Returns PDF bytes."""
    st = _styles()
    generated = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")

    def chrome(canvas, doc):
        canvas.saveState()
        w, h = A4
        canvas.setFillColor(INK); canvas.rect(0, h - 16 * mm, w, 16 * mm, stroke=0, fill=1)
        canvas.setFillColor(ACCENT); canvas.rect(0, h - 16.8 * mm, w, 0.8 * mm, stroke=0, fill=1)
        canvas.setFillColor(colors.white); canvas.setFont("Helvetica-Bold", 12)
        canvas.drawString(15 * mm, h - 10.5 * mm, "RetailQC")
        canvas.setFont("Helvetica", 9); canvas.drawRightString(w - 15 * mm, h - 10.5 * mm, "Product inspection report")
        canvas.setFillColor(MUTED); canvas.setFont("Helvetica", 7.5)
        canvas.drawString(15 * mm, 9 * mm, _t(f"Generated {generated} for {username}"))
        canvas.drawRightString(w - 15 * mm, 9 * mm, f"Page {doc.page}")
        canvas.restoreState()

    buf = io.BytesIO()
    doc = BaseDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=24 * mm,
                          bottomMargin=16 * mm, title="RetailQC inspection report", author="RetailQC")
    doc.addPageTemplates([PageTemplate(id="main", frames=[Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height,
                                                               leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)],
                                       onPage=chrome)])
    story = []
    if len(items) > 1:
        story += _summary_flow(items, upload_dir, st, username)
    for i, item in enumerate(items):
        if i > 0 or len(items) > 1:
            story.append(PageBreak())
        story += _item_flow(item, upload_dir, st)
    doc.build(story)
    return buf.getvalue()
