"""
main.py  –  FastAPI Application Entry Point

Endpoints
---------
POST /submissions/upload
    Upload a CSV/XLSX formula file + product metadata.
    Returns the full compliance report JSON.

GET  /submissions
    List all past submissions.

GET  /submissions/{submission_id}
    Retrieve the compliance report for a given submission.

GET  /submissions/{submission_id}/pdf
    Download the PDF compliance report.

GET  /regulations/prohibited
    List all prohibited ingredients.

GET  /regulations/restricted
    List all restricted ingredients with concentration limits.

GET  /regulations/categories
    List all supported product categories.

DELETE /submissions/{submission_id}
    Remove a submission and its data.

Changes from original:
  - validate_formula() now returns 3 values (violations, status, label_requirements)
  - _ingredient_status: "not_in_database" now correctly returns "review" (not "ok")
  - compliant_count now only counts ingredients with status == "ok"
  - label_requirements wired through to ComplianceReport response
  - Added GET /regulations/categories endpoint
"""

import os, sys
sys.path.insert(0, os.path.dirname(__file__))

from fastapi import FastAPI, File, Form, UploadFile, HTTPException
from fastapi.responses import Response, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from typing import List

from database import init_db, get_connection
from models import (
    ComplianceReport, SubmissionListItem, ViolationOut,
    IngredientResult, LabelRequirement,
)
from parser import parse_csv, parse_xlsx
from validator import validate_formula
from report import generate_pdf_report

# ── Initialise DB on startup ──────────────────────────────────────────────── #
init_db()

# ── App ───────────────────────────────────────────────────────────────────── #
app = FastAPI(
    title="COFEPRIS Cosmetic Compliance Check Tool",
    description=(
        "Automated validation of cosmetic ingredient formulations "
        "against Mexican COFEPRIS regulations (NOM-141-SSA1-2012).\n\n"
        "**How to use:**\n"
        "1. `POST /submissions/upload` – upload a CSV/XLSX formula file.\n"
        "2. Receive a full compliance report (violations + labeling requirements).\n"
        "3. `GET /submissions/{id}/pdf` – download the PDF report.\n"
        "4. Explore `/regulations/prohibited` and `/regulations/restricted` "
        "to inspect the reference dataset."
    ),
    version="1.1.0",
    contact={"name": "COFEPRIS Compliance Tool", "email": "compliance@example.mx"},
    license_info={"name": "MIT"},
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Supported product categories
PRODUCT_CATEGORIES = [
    "leave-on",
    "rinse-off",
    "eye",
    "oral",
    "aerosol",
]


# ═══════════════════════════════════════════════════════════════════════════ #
#  Helpers                                                                    #
# ═══════════════════════════════════════════════════════════════════════════ #

def _ingredient_status(ing_name: str, violations: list) -> str:
    """
    Derive display status from the violations list for one ingredient.

    FIX: Previously 'not_in_database' was returned as 'ok', which inflated
    the compliant_count and gave a false sense of safety. Unknown ingredients
    are now returned as 'review' so users know to manually verify them.
    """
    related = [v for v in violations if v["ingredient_name"].lower() == ing_name.lower()]
    if not related:
        return "ok"

    types      = {v["violation_type"] for v in related}
    severities = {v["severity"]       for v in related}

    if "critical" in severities:
        if "prohibited" in types:
            return "prohibited"
        return "violation"   # concentration_exceeded or category_not_allowed

    if "warning" in severities:
        return "warning"     # concentration_unknown

    if "not_in_database" in types:
        return "review"      # FIX: was "ok" — now correctly shows as needing review

    return "info"


def _build_summary(status: str, product_name: str, category: str,
                   violations: list, total: int,
                   label_count: int) -> str:
    criticals = [v for v in violations if v["severity"] == "critical"]
    warnings  = [v for v in violations if v["severity"] == "warning"]
    reviews   = [v for v in violations if v["violation_type"] == "not_in_database"]

    if status == "compliant":
        parts = [
            f"Product '{product_name}' ({category}) passed COFEPRIS compliance "
            f"validation for all {total} ingredient(s)."
        ]
        if warnings:
            parts.append(
                f"{len(warnings)} restricted ingredient(s) have unknown concentrations "
                "and could not be fully verified — supply concentrations for a complete check."
            )
        if reviews:
            parts.append(
                f"{len(reviews)} ingredient(s) were not found in the COFEPRIS reference "
                "database and require manual verification of their regulatory status."
            )
        if label_count:
            parts.append(
                f"{label_count} ingredient(s) carry mandatory labeling obligations under "
                "COFEPRIS regulations — see the Labeling Requirements section."
            )
        parts.append(
            "Ensure all labeling requirements are fulfilled before product submission."
        )
        return " ".join(parts)
    else:
        prob = [v for v in criticals if v["violation_type"] == "prohibited"]
        conc = [v for v in criticals if v["violation_type"] == "concentration_exceeded"]
        cat  = [v for v in criticals if v["violation_type"] == "category_not_allowed"]
        parts = [
            f"Product '{product_name}' ({category}) is NON-COMPLIANT with COFEPRIS regulations."
        ]
        if prob:
            parts.append(
                f"{len(prob)} prohibited ingredient(s) detected "
                f"({', '.join(v['ingredient_name'] for v in prob)}) — "
                "must be removed before regulatory submission."
            )
        if conc:
            parts.append(
                f"{len(conc)} concentration violation(s) — "
                "reduce ingredient level(s) to within COFEPRIS permitted limits."
            )
        if cat:
            parts.append(
                f"{len(cat)} category restriction violation(s) — "
                "the ingredient(s) are not permitted in this product category."
            )
        parts.append("Please revise the formulation before regulatory submission.")
        return " ".join(parts)


# ═══════════════════════════════════════════════════════════════════════════ #
#  Routes                                                                     #
# ═══════════════════════════════════════════════════════════════════════════ #

@app.post(
    "/submissions/upload",
    response_model=ComplianceReport,
    summary="Upload a formula file and receive a compliance report",
    tags=["Submissions"],
)
async def upload_formula(
    file:             UploadFile = File(..., description="CSV or XLSX ingredient formula file"),
    product_name:     str        = Form(..., description="Commercial product name"),
    product_category: str        = Form(..., description="leave-on | rinse-off | eye | oral | aerosol"),
):
    # ── Validate file type ──────────────────────────────────────────────── #
    fname   = file.filename or "upload"
    content = await file.read()

    if fname.lower().endswith(".csv"):
        try:
            ingredients = parse_csv(content, fname)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
    elif fname.lower().endswith((".xlsx", ".xls")):
        try:
            ingredients = parse_xlsx(content, fname)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
    else:
        raise HTTPException(
            status_code=415,
            detail="Unsupported file type. Please upload a .csv or .xlsx file."
        )

    # ── Persist submission ──────────────────────────────────────────────── #
    conn = get_connection()
    cur  = conn.cursor()
    cur.execute(
        "INSERT INTO submissions (filename, product_name, product_category, status) VALUES (?,?,?,?)",
        (fname, product_name, product_category, "pending")
    )
    sub_id = cur.lastrowid

    cur.executemany(
        "INSERT INTO submission_ingredients (submission_id, ingredient_name, concentration, unit) "
        "VALUES (?,?,?,?)",
        [(sub_id, i["ingredient_name"], i.get("concentration"), i.get("unit", "%"))
         for i in ingredients],
    )
    conn.commit()

    # ── Validate ────────────────────────────────────────────────────────── #
    violations, status, label_reqs = validate_formula(sub_id, product_category, ingredients)

    # ── Persist violations ──────────────────────────────────────────────── #
    if violations:
        cur.executemany(
            "INSERT INTO violations (submission_id, ingredient_name, violation_type, severity, detail) "
            "VALUES (:submission_id,:ingredient_name,:violation_type,:severity,:detail)",
            violations,
        )
    cur.execute("UPDATE submissions SET status=? WHERE id=?", (status, sub_id))
    conn.commit()

    row = cur.execute("SELECT submitted_at FROM submissions WHERE id=?", (sub_id,)).fetchone()
    submitted_at = row["submitted_at"] if row else ""
    conn.close()

    # ── Build response ───────────────────────────────────────────────────── #
    ing_results = [
        IngredientResult(
            ingredient_name=i["ingredient_name"],
            concentration=i.get("concentration"),
            unit=i.get("unit", "%"),
            status=_ingredient_status(i["ingredient_name"], violations),
        )
        for i in ingredients
    ]

    # FIX: compliant_count counts only verified-ok ingredients (not "review")
    compliant_count = sum(1 for r in ing_results if r.status == "ok")
    violation_count = sum(1 for v in violations if v["severity"] == "critical")
    warning_count   = sum(1 for v in violations if v["severity"] in ("warning", "info"))

    viol_out = [
        ViolationOut(
            ingredient_name=v["ingredient_name"],
            violation_type=v["violation_type"],
            severity=v["severity"],
            detail=v["detail"],
        )
        for v in violations
    ]

    label_out = [
        LabelRequirement(
            ingredient_name=lr["ingredient_name"],
            condition=lr["condition"],
            regulation=lr["regulation"],
        )
        for lr in label_reqs
    ]

    summary = _build_summary(
        status, product_name, product_category,
        violations, len(ingredients), len(label_out)
    )

    return ComplianceReport(
        submission_id    = sub_id,
        product_name     = product_name,
        product_category = product_category,
        filename         = fname,
        submitted_at     = submitted_at,
        overall_status   = status,
        total_ingredients= len(ingredients),
        compliant_count  = compliant_count,
        violation_count  = violation_count,
        warning_count    = warning_count,
        ingredients      = ing_results,
        violations       = viol_out,
        label_requirements = label_out,
        summary          = summary,
    )


# ── List submissions ─────────────────────────────────────────────────────── #

@app.get(
    "/submissions",
    response_model=List[SubmissionListItem],
    summary="List all past submissions",
    tags=["Submissions"],
)
def list_submissions():
    conn = get_connection()
    rows = conn.execute(
        "SELECT id, product_name, product_category, filename, submitted_at, status "
        "FROM submissions ORDER BY id DESC"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ── Get one submission report ────────────────────────────────────────────── #

@app.get(
    "/submissions/{submission_id}",
    response_model=ComplianceReport,
    summary="Get compliance report for a submission",
    tags=["Submissions"],
)
def get_submission(submission_id: int):
    conn = get_connection()
    sub = conn.execute(
        "SELECT * FROM submissions WHERE id=?", (submission_id,)
    ).fetchone()
    if not sub:
        raise HTTPException(status_code=404, detail=f"Submission {submission_id} not found.")

    ingredients = conn.execute(
        "SELECT ingredient_name, concentration, unit FROM submission_ingredients WHERE submission_id=?",
        (submission_id,)
    ).fetchall()

    violations = conn.execute(
        "SELECT ingredient_name, violation_type, severity, detail FROM violations WHERE submission_id=?",
        (submission_id,)
    ).fetchall()
    conn.close()

    viol_list   = [dict(v) for v in violations]
    ing_results = [
        IngredientResult(
            ingredient_name=i["ingredient_name"],
            concentration=i["concentration"],
            unit=i["unit"],
            status=_ingredient_status(i["ingredient_name"], viol_list),
        )
        for i in ingredients
    ]
    viol_out = [
        ViolationOut(
            ingredient_name=v["ingredient_name"],
            violation_type=v["violation_type"],
            severity=v["severity"],
            detail=v["detail"],
        )
        for v in violations
    ]

    # Re-run label requirement extraction for GET (not stored in DB)
    from validator import _lookup_restricted, get_connection as _gc
    _conn = _gc()
    _cur  = _conn.cursor()
    label_reqs = []
    category = sub["product_category"].lower().strip()
    for i in ingredients:
        name = i["ingredient_name"]
        conc = i["concentration"]
        restricted_rows = _lookup_restricted(_cur, name)
        from validator import _add_label_req
        for r in restricted_rows:
            allowed_cats = [c.strip().lower() for c in (r["allowed_categories"] or "").split(",") if c.strip()]
            if not allowed_cats or category in allowed_cats:
                if conc is None or conc <= r["max_concentration"]:
                    _add_label_req(label_reqs, name, r)
    _conn.close()

    label_out = [
        LabelRequirement(
            ingredient_name=lr["ingredient_name"],
            condition=lr["condition"],
            regulation=lr["regulation"],
        )
        for lr in label_reqs
    ]

    compliant_count = sum(1 for i in ing_results if i.status == "ok")
    violation_count = sum(1 for v in viol_list   if v["severity"] == "critical")
    warning_count   = sum(1 for v in viol_list   if v["severity"] in ("warning", "info"))

    summary = _build_summary(
        sub["status"], sub["product_name"], sub["product_category"],
        viol_list, len(ingredients), len(label_out)
    )

    return ComplianceReport(
        submission_id    = submission_id,
        product_name     = sub["product_name"],
        product_category = sub["product_category"],
        filename         = sub["filename"],
        submitted_at     = sub["submitted_at"],
        overall_status   = sub["status"],
        total_ingredients= len(ingredients),
        compliant_count  = compliant_count,
        violation_count  = violation_count,
        warning_count    = warning_count,
        ingredients      = ing_results,
        violations       = viol_out,
        label_requirements = label_out,
        summary          = summary,
    )


# ── Download PDF ─────────────────────────────────────────────────────────── #

@app.get(
    "/submissions/{submission_id}/pdf",
    summary="Download PDF compliance report",
    tags=["Submissions"],
    responses={200: {"content": {"application/pdf": {}}}},
)
def download_pdf(submission_id: int):
    report = get_submission(submission_id)
    pdf_bytes = generate_pdf_report(report.model_dump())
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                f'attachment; filename="compliance_report_{submission_id}.pdf"'
            )
        },
    )


# ── Delete submission ────────────────────────────────────────────────────── #

@app.delete(
    "/submissions/{submission_id}",
    summary="Delete a submission and all its data",
    tags=["Submissions"],
)
def delete_submission(submission_id: int):
    conn = get_connection()
    sub = conn.execute("SELECT id FROM submissions WHERE id=?", (submission_id,)).fetchone()
    if not sub:
        raise HTTPException(status_code=404, detail=f"Submission {submission_id} not found.")
    conn.execute("DELETE FROM violations             WHERE submission_id=?", (submission_id,))
    conn.execute("DELETE FROM submission_ingredients WHERE submission_id=?", (submission_id,))
    conn.execute("DELETE FROM submissions             WHERE id=?",           (submission_id,))
    conn.commit()
    conn.close()
    return {"message": f"Submission {submission_id} deleted successfully."}


# ── Regulatory reference endpoints ───────────────────────────────────────── #

@app.get(
    "/regulations/prohibited",
    summary="List all COFEPRIS prohibited ingredients",
    tags=["Regulations"],
)
def get_prohibited():
    conn = get_connection()
    rows = conn.execute("SELECT * FROM prohibited_ingredients ORDER BY name").fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.get(
    "/regulations/restricted",
    summary="List all COFEPRIS restricted ingredients with concentration limits",
    tags=["Regulations"],
)
def get_restricted():
    conn = get_connection()
    rows = conn.execute("SELECT * FROM restricted_ingredients ORDER BY name").fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.get(
    "/regulations/categories",
    summary="List all supported product categories",
    tags=["Regulations"],
)
def get_categories():
    """Returns the valid product category values accepted by the upload endpoint."""
    return {
        "categories": PRODUCT_CATEGORIES,
        "description": (
            "Use one of these values in the product_category field when uploading "
            "a formula. Category affects which restricted ingredients are permitted "
            "and at what concentration."
        ),
    }


# ── Health check ─────────────────────────────────────────────────────────── #

@app.get("/health", tags=["System"])
def health():
    return {"status": "ok", "version": "1.1.0"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host="127.0.0.1",
        port=8000,
        log_level="info",
        reload=False,
    )
