"""
report.py  –  Report Generation Module (ReportLab PDF)

Produces a professional, colour-coded PDF compliance report with:
  - Cover section (product info, date, overall status)
  - Summary stats strip
  - Ingredient analysis table
  - Violations & Warnings table (colour-coded by severity)
  - Labeling Requirements table (NEW – per problem statement)
  - Footer with COFEPRIS reference

Change from original:
  - Added "Labeling Requirements" section to the PDF output.
  - Added "review" status colour handling for unknown ingredients.
"""

import io
from datetime import datetime
from typing import Any, Dict

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm, cm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    HRFlowable, KeepTogether,
)

# ── Brand colours ──────────────────────────────────────────────────────────── #
BRAND_DARK   = colors.HexColor("#1B3A5C")
BRAND_MID    = colors.HexColor("#2E86AB")
BRAND_LIGHT  = colors.HexColor("#EBF5FB")
COLOR_RED    = colors.HexColor("#C0392B")
COLOR_ORANGE = colors.HexColor("#E67E22")
COLOR_GREEN  = colors.HexColor("#1E8449")
COLOR_GREY   = colors.HexColor("#717D7E")
COLOR_PURPLE = colors.HexColor("#6C3483")   # for "review" status
COLOR_WHITE  = colors.white
COLOR_LRED   = colors.HexColor("#FADBD8")
COLOR_LORANGE= colors.HexColor("#FAE5D3")
COLOR_LGREEN = colors.HexColor("#D5F5E3")
COLOR_LGREY  = colors.HexColor("#EAECEE")
COLOR_LPURPLE= colors.HexColor("#F4ECF7")   # for "review" status background


def _styles():
    return {
        "title": ParagraphStyle("title",
            fontName="Helvetica-Bold", fontSize=20,
            textColor=COLOR_WHITE, alignment=TA_CENTER, spaceAfter=4),
        "subtitle": ParagraphStyle("subtitle",
            fontName="Helvetica", fontSize=11,
            textColor=COLOR_WHITE, alignment=TA_CENTER),
        "section": ParagraphStyle("section",
            fontName="Helvetica-Bold", fontSize=12,
            textColor=BRAND_DARK, spaceBefore=10, spaceAfter=4),
        "body": ParagraphStyle("body",
            fontName="Helvetica", fontSize=9,
            textColor=colors.black, leading=13),
        "small": ParagraphStyle("small",
            fontName="Helvetica", fontSize=8,
            textColor=COLOR_GREY, leading=11),
        "footer": ParagraphStyle("footer",
            fontName="Helvetica-Oblique", fontSize=7.5,
            textColor=COLOR_GREY, alignment=TA_CENTER),
        "badge_ok": ParagraphStyle("badge_ok",
            fontName="Helvetica-Bold", fontSize=10,
            textColor=COLOR_GREEN, alignment=TA_CENTER),
        "badge_fail": ParagraphStyle("badge_fail",
            fontName="Helvetica-Bold", fontSize=10,
            textColor=COLOR_RED, alignment=TA_CENTER),
        "cell": ParagraphStyle("cell",
            fontName="Helvetica", fontSize=8, leading=11),
        "cell_bold": ParagraphStyle("cell_bold",
            fontName="Helvetica-Bold", fontSize=8, leading=11),
    }


def _severity_color(severity: str):
    return {
        "critical": (COLOR_RED,    COLOR_LRED),
        "warning":  (COLOR_ORANGE, COLOR_LORANGE),
        "info":     (COLOR_GREY,   COLOR_LGREY),
    }.get(severity, (COLOR_GREY, COLOR_LGREY))


def _status_color(status: str):
    if status == "ok":
        return (COLOR_GREEN,  COLOR_LGREEN)
    if status in ("warning", "concentration_unknown"):
        return (COLOR_ORANGE, COLOR_LORANGE)
    if status == "review":
        return (COLOR_PURPLE, COLOR_LPURPLE)
    return (COLOR_RED, COLOR_LRED)


def generate_pdf_report(report: Dict[str, Any]) -> bytes:
    """
    Generate a PDF compliance report.
    `report` is the dict from ComplianceReport.model_dump().
    Returns raw PDF bytes.
    """
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=2*cm, rightMargin=2*cm,
        topMargin=2*cm,  bottomMargin=2*cm,
    )
    W = A4[0] - 4*cm
    S = _styles()
    story = []

    # ── Header banner ──────────────────────────────────────────────────── #
    banner = Table([[Paragraph("COFEPRIS Cosmetic Compliance Report", S["title"])]],
                   colWidths=[W])
    banner.setStyle(TableStyle([
        ("BACKGROUND",    (0,0), (-1,-1), BRAND_DARK),
        ("TOPPADDING",    (0,0), (-1,-1), 14),
        ("BOTTOMPADDING", (0,0), (-1,-1), 14),
        ("LEFTPADDING",   (0,0), (-1,-1), 10),
        ("RIGHTPADDING",  (0,0), (-1,-1), 10),
    ]))
    story.append(banner)
    story.append(Spacer(1, 8))

    # ── Product info table ─────────────────────────────────────────────── #
    is_compliant = report["overall_status"] == "compliant"
    status_label = "✔  COMPLIANT" if is_compliant else "✘  NON-COMPLIANT"
    status_style = S["badge_ok"] if is_compliant else S["badge_fail"]
    status_bg    = COLOR_LGREEN   if is_compliant else COLOR_LRED

    info_data = [
        ["Product Name",  report["product_name"],
         "Category",      report["product_category"]],
        ["File",          report["filename"],
         "Date",          str(report["submitted_at"])[:19]],
        ["Submission ID", f"#{report['submission_id']}",
         "Overall Status", Paragraph(status_label, status_style)],
    ]
    info_tbl = Table(info_data, colWidths=[3.2*cm, 6.8*cm, 3.2*cm, 4.8*cm])
    info_tbl.setStyle(TableStyle([
        ("BACKGROUND",    (0,0), (0,-1), BRAND_LIGHT),
        ("BACKGROUND",    (2,0), (2,-1), BRAND_LIGHT),
        ("BACKGROUND",    (3,2), (3,2),  status_bg),
        ("FONTNAME",      (0,0), (0,-1), "Helvetica-Bold"),
        ("FONTNAME",      (2,0), (2,-1), "Helvetica-Bold"),
        ("FONTSIZE",      (0,0), (-1,-1), 8.5),
        ("VALIGN",        (0,0), (-1,-1), "MIDDLE"),
        ("GRID",          (0,0), (-1,-1), 0.4, colors.HexColor("#BDC3C7")),
        ("TOPPADDING",    (0,0), (-1,-1), 5),
        ("BOTTOMPADDING", (0,0), (-1,-1), 5),
        ("LEFTPADDING",   (0,0), (-1,-1), 6),
    ]))
    story.append(info_tbl)
    story.append(Spacer(1, 10))

    # ── Summary stats strip ────────────────────────────────────────────── #
    stats = [
        ("Total Ingredients", str(report["total_ingredients"]), BRAND_LIGHT, BRAND_DARK),
        ("Compliant",         str(report["compliant_count"]),   COLOR_LGREEN, COLOR_GREEN),
        ("Violations",        str(report["violation_count"]),   COLOR_LRED,   COLOR_RED),
        ("Warnings",          str(report["warning_count"]),     COLOR_LORANGE,COLOR_ORANGE),
    ]
    stat_cells = []
    for label, value, bg, fg in stats:
        cell_tbl = Table(
            [[Paragraph(value, ParagraphStyle("sv", fontName="Helvetica-Bold",
                                              fontSize=20, textColor=fg, alignment=TA_CENTER))],
             [Paragraph(label, ParagraphStyle("sl", fontName="Helvetica", fontSize=8,
                                              textColor=fg, alignment=TA_CENTER))]],
            colWidths=[W/4 - 3],
        )
        cell_tbl.setStyle(TableStyle([
            ("BACKGROUND",    (0,0), (-1,-1), bg),
            ("TOPPADDING",    (0,0), (-1,-1), 8),
            ("BOTTOMPADDING", (0,0), (-1,-1), 8),
        ]))
        stat_cells.append(cell_tbl)

    stats_row = Table([stat_cells], colWidths=[W/4]*4)
    stats_row.setStyle(TableStyle([
        ("LEFTPADDING",  (0,0), (-1,-1), 2),
        ("RIGHTPADDING", (0,0), (-1,-1), 2),
    ]))
    story.append(stats_row)
    story.append(Spacer(1, 12))

    # ── Ingredient analysis table ──────────────────────────────────────── #
    story.append(Paragraph("Ingredient Analysis", S["section"]))
    story.append(HRFlowable(width=W, thickness=1, color=BRAND_MID, spaceAfter=6))

    STATUS_LABELS = {
        "ok":          "OK",
        "prohibited":  "PROHIBITED",
        "violation":   "VIOLATION",
        "warning":     "WARNING",
        "review":      "REVIEW",       # NEW: unknown ingredients
        "info":        "INFO",
    }

    ing_header = ["#", "Ingredient Name", "Concentration", "Unit", "Status"]
    ing_rows   = [ing_header]
    for i, ing in enumerate(report["ingredients"], 1):
        conc_str = str(ing["concentration"]) if ing["concentration"] is not None else "N/A"
        status   = ing["status"]
        ing_rows.append([
            str(i),
            Paragraph(ing["ingredient_name"], S["cell"]),
            conc_str,
            ing.get("unit") or "%",
            Paragraph(STATUS_LABELS.get(status, status.upper()), S["cell_bold"]),
        ])

    ing_tbl = Table(ing_rows, colWidths=[1*cm, 9*cm, 2.2*cm, 1.5*cm, 4.3*cm])
    ing_style = TableStyle([
        ("BACKGROUND",    (0,0), (-1,0), BRAND_DARK),
        ("TEXTCOLOR",     (0,0), (-1,0), COLOR_WHITE),
        ("FONTNAME",      (0,0), (-1,0), "Helvetica-Bold"),
        ("FONTSIZE",      (0,0), (-1,-1), 8),
        ("ALIGN",         (0,0), (0,-1), "CENTER"),
        ("ALIGN",         (2,0), (3,-1), "CENTER"),
        ("VALIGN",        (0,0), (-1,-1), "MIDDLE"),
        ("GRID",          (0,0), (-1,-1), 0.3, colors.HexColor("#BDC3C7")),
        ("TOPPADDING",    (0,0), (-1,-1), 4),
        ("BOTTOMPADDING", (0,0), (-1,-1), 4),
        ("LEFTPADDING",   (0,0), (-1,-1), 5),
        ("ROWBACKGROUNDS",(0,1), (-1,-1), [COLOR_WHITE, BRAND_LIGHT]),
    ])
    for i, ing in enumerate(report["ingredients"], 1):
        status = ing["status"]
        if status in ("prohibited", "violation"):
            ing_style.add("BACKGROUND", (4, i), (4, i), COLOR_LRED)
            ing_style.add("TEXTCOLOR",  (4, i), (4, i), COLOR_RED)
        elif status == "warning":
            ing_style.add("BACKGROUND", (4, i), (4, i), COLOR_LORANGE)
            ing_style.add("TEXTCOLOR",  (4, i), (4, i), COLOR_ORANGE)
        elif status == "ok":
            ing_style.add("TEXTCOLOR",  (4, i), (4, i), COLOR_GREEN)
        elif status == "review":
            ing_style.add("BACKGROUND", (4, i), (4, i), COLOR_LPURPLE)
            ing_style.add("TEXTCOLOR",  (4, i), (4, i), COLOR_PURPLE)

    ing_tbl.setStyle(ing_style)
    story.append(ing_tbl)
    story.append(Spacer(1, 14))

    # ── Violations & Warnings detail table ────────────────────────────── #
    critical_and_warnings = [
        v for v in report["violations"]
        if v["severity"] in ("critical", "warning")
    ]
    if critical_and_warnings:
        story.append(Paragraph("Violation & Warning Details", S["section"]))
        story.append(HRFlowable(width=W, thickness=1, color=BRAND_MID, spaceAfter=6))

        viol_header = ["Severity", "Ingredient", "Type", "Detail"]
        viol_rows   = [viol_header]
        for v in critical_and_warnings:
            fc, bg = _severity_color(v["severity"])
            viol_rows.append([
                Paragraph(v["severity"].upper(), ParagraphStyle(
                    "vs", fontName="Helvetica-Bold", fontSize=7.5,
                    textColor=fc, alignment=TA_CENTER)),
                Paragraph(v["ingredient_name"], S["cell"]),
                Paragraph(v["violation_type"].replace("_", " ").title(), S["cell"]),
                Paragraph(v["detail"], S["cell"]),
            ])

        viol_tbl = Table(viol_rows, colWidths=[2*cm, 3.5*cm, 3.2*cm, 9.3*cm])
        viol_style = TableStyle([
            ("BACKGROUND",    (0,0), (-1,0), BRAND_DARK),
            ("TEXTCOLOR",     (0,0), (-1,0), COLOR_WHITE),
            ("FONTNAME",      (0,0), (-1,0), "Helvetica-Bold"),
            ("FONTSIZE",      (0,0), (-1,-1), 7.5),
            ("VALIGN",        (0,0), (-1,-1), "TOP"),
            ("ALIGN",         (0,0), (0,-1), "CENTER"),
            ("GRID",          (0,0), (-1,-1), 0.3, colors.HexColor("#BDC3C7")),
            ("TOPPADDING",    (0,0), (-1,-1), 4),
            ("BOTTOMPADDING", (0,0), (-1,-1), 4),
            ("LEFTPADDING",   (0,0), (-1,-1), 5),
            ("ROWBACKGROUNDS",(0,1), (-1,-1), [COLOR_WHITE, BRAND_LIGHT]),
        ])
        for i, v in enumerate(critical_and_warnings, 1):
            _, bg = _severity_color(v["severity"])
            viol_style.add("BACKGROUND", (0, i), (0, i), bg)
        viol_tbl.setStyle(viol_style)
        story.append(viol_tbl)
        story.append(Spacer(1, 14))

    # ── Labeling Requirements table (NEW) ─────────────────────────────── #
    label_reqs = report.get("label_requirements", [])
    if label_reqs:
        story.append(Paragraph("Mandatory Labeling Requirements", S["section"]))
        story.append(HRFlowable(width=W, thickness=1, color=BRAND_MID, spaceAfter=6))
        story.append(Paragraph(
            "The following restricted ingredients in this formulation carry mandatory "
            "labeling and usage obligations under COFEPRIS regulations. "
            "All conditions below must be reflected on the product label before submission.",
            S["body"]
        ))
        story.append(Spacer(1, 6))

        lbl_header = ["Ingredient", "Labeling / Usage Conditions", "Regulation"]
        lbl_rows   = [lbl_header]
        for lr in label_reqs:
            lbl_rows.append([
                Paragraph(lr["ingredient_name"], S["cell_bold"]),
                Paragraph(lr["condition"],       S["cell"]),
                Paragraph(lr["regulation"],      S["small"]),
            ])

        lbl_tbl = Table(lbl_rows, colWidths=[3.5*cm, 11.5*cm, 3*cm])
        lbl_style = TableStyle([
            ("BACKGROUND",    (0,0), (-1,0), BRAND_DARK),
            ("TEXTCOLOR",     (0,0), (-1,0), COLOR_WHITE),
            ("FONTNAME",      (0,0), (-1,0), "Helvetica-Bold"),
            ("FONTSIZE",      (0,0), (-1,-1), 8),
            ("VALIGN",        (0,0), (-1,-1), "TOP"),
            ("GRID",          (0,0), (-1,-1), 0.3, colors.HexColor("#BDC3C7")),
            ("TOPPADDING",    (0,0), (-1,-1), 5),
            ("BOTTOMPADDING", (0,0), (-1,-1), 5),
            ("LEFTPADDING",   (0,0), (-1,-1), 5),
            ("ROWBACKGROUNDS",(0,1), (-1,-1), [COLOR_WHITE, COLOR_LPURPLE]),
        ])
        lbl_tbl.setStyle(lbl_style)
        story.append(lbl_tbl)
        story.append(Spacer(1, 14))

    # ── Compliance Summary ─────────────────────────────────────────────── #
    story.append(Paragraph("Compliance Summary", S["section"]))
    story.append(HRFlowable(width=W, thickness=1, color=BRAND_MID, spaceAfter=6))
    story.append(Paragraph(report["summary"], S["body"]))
    story.append(Spacer(1, 16))

    # ── Footer ──────────────────────────────────────────────────────────── #
    story.append(HRFlowable(width=W, thickness=0.5, color=BRAND_MID, spaceAfter=4))
    story.append(Paragraph(
        "This report is generated automatically based on the COFEPRIS regulatory reference dataset "
        "(NOM-141-SSA1-2012 and related circulars). It is not a substitute for official regulatory "
        "review. Always consult a certified regulatory affairs professional for final compliance "
        f"determination. Report generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        S["footer"]
    ))

    doc.build(story)
    return buf.getvalue()
