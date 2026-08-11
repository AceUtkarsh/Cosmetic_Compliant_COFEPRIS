"""
models.py  –  Pydantic request/response schemas

Changes from original:
  - Added LabelRequirement model (new – for labeling conditions of restricted ingredients)
  - Added label_requirements field to ComplianceReport
  - IngredientResult status now includes "review" for unknown ingredients
"""

from pydantic import BaseModel, Field
from typing import List, Optional


# ── Ingredient ────────────────────────────────────────────────────────────── #

class IngredientIn(BaseModel):
    ingredient_name: str
    concentration: Optional[float] = None
    unit: Optional[str] = "%"


# ── Submission ────────────────────────────────────────────────────────────── #

class SubmissionCreate(BaseModel):
    product_name: str
    product_category: str = Field(
        ...,
        description="One of: leave-on | rinse-off | eye | oral | aerosol"
    )


# ── Violation ────────────────────────────────────────────────────────────── #

class ViolationOut(BaseModel):
    ingredient_name: str
    violation_type: str
    severity: str         # critical | warning | info
    detail: str


# ── Label Requirement (NEW) ───────────────────────────────────────────────── #

class LabelRequirement(BaseModel):
    ingredient_name: str
    condition: str        # The labeling/usage condition from COFEPRIS regulation
    regulation: str       # Source regulation reference


# ── Ingredient result ─────────────────────────────────────────────────────── #

class IngredientResult(BaseModel):
    ingredient_name: str
    concentration: Optional[float]
    unit: Optional[str]
    status: str           # ok | prohibited | violation | warning | review


# ── Full compliance report ────────────────────────────────────────────────── #

class ComplianceReport(BaseModel):
    submission_id: int
    product_name: str
    product_category: str
    filename: str
    submitted_at: str
    overall_status: str                       # compliant | non-compliant
    total_ingredients: int
    compliant_count: int
    violation_count: int
    warning_count: int
    ingredients: List[IngredientResult]
    violations: List[ViolationOut]
    label_requirements: List[LabelRequirement]  # NEW: labeling obligations
    summary: str


# ── List item ─────────────────────────────────────────────────────────────── #

class SubmissionListItem(BaseModel):
    id: int
    product_name: str
    product_category: str
    filename: str
    submitted_at: str
    status: str
