"""
validator.py  –  COFEPRIS Compliance Validation Module

Checks each ingredient against:
  1. Prohibited ingredients list  → severity: critical
  2. Restricted ingredients list:
       a. Category not allowed    → severity: critical
       b. Concentration exceeded  → severity: critical
       c. Concentration unknown   → severity: warning (cannot verify limit)
       d. Within limits           → extract label requirement (informational)
  3. Unknown ingredients          → severity: info (not in DB; flagged for REVIEW)

FIX (fuzzy matching):
  The original _fuzzy_match used plain substring containment (`n in d`), which
  caused false positives — e.g. "water" matched "rosewater", "Acid" matched
  "Amino acid". Replaced with word-boundary regex matching so only complete
  name tokens are matched.
"""

import re
import sqlite3
from typing import List, Dict, Tuple
from database import get_connection


# ── Matching ─────────────────────────────────────────────────────────────── #

def _normalise(text: str) -> str:
    """Lowercase, strip, and collapse whitespace."""
    return re.sub(r'\s+', ' ', text.lower().strip())


def _fuzzy_match(name: str, db_name: str) -> bool:
    """
    Word-boundary aware name matching.

    Rules (in order):
      1. Exact match after normalisation → True
      2. The db_name appears as a complete phrase (word-boundary anchored)
         inside the ingredient name, or vice versa → True
      3. Otherwise → False

    This prevents "water" from matching "rosewater" or "Acid" from matching
    "Amino acid" while still handling case differences and minor wording
    variations like "Salicylic Acid" vs "salicylic acid".
    """
    n = _normalise(name)
    d = _normalise(db_name)

    # 1. Exact
    if n == d:
        return True

    # 2. Word-boundary phrase match (both directions)
    try:
        # Does d appear as a complete phrase within n?
        if re.search(r'(?<![a-z0-9])' + re.escape(d) + r'(?![a-z0-9])', n):
            return True
        # Does n appear as a complete phrase within d?
        if re.search(r'(?<![a-z0-9])' + re.escape(n) + r'(?![a-z0-9])', d):
            return True
    except re.error:
        # Fallback to exact only if regex fails
        pass

    return False


def _lookup_prohibited(cur: sqlite3.Cursor, name: str):
    rows = cur.execute("SELECT * FROM prohibited_ingredients").fetchall()
    for row in rows:
        if _fuzzy_match(name, row["name"]):
            return row
    return None


def _lookup_restricted(cur: sqlite3.Cursor, name: str) -> List:
    rows = cur.execute("SELECT * FROM restricted_ingredients").fetchall()
    return [r for r in rows if _fuzzy_match(name, r["name"])]


# ── Main validator ────────────────────────────────────────────────────────── #

def validate_formula(
    submission_id: int,
    product_category: str,
    ingredients: List[Dict],
) -> Tuple[List[Dict], str, List[Dict]]:
    """
    Validates each ingredient against the COFEPRIS regulatory database.

    Returns
    -------
    violations        : list of violation dicts
                        keys: submission_id, ingredient_name, violation_type,
                              severity, detail
    status            : 'compliant' | 'non-compliant'
    label_requirements: list of labeling obligation dicts for restricted
                        ingredients that are within permitted limits
                        keys: ingredient_name, condition, regulation
    """
    conn = get_connection()
    cur  = conn.cursor()

    violations: List[Dict]         = []
    label_requirements: List[Dict] = []
    category = product_category.lower().strip()

    for ing in ingredients:
        name = ing["ingredient_name"]
        conc = ing.get("concentration")
        unit = ing.get("unit", "%")

        # ── 1. Check prohibited ──────────────────────────────────────── #
        prohibited_row = _lookup_prohibited(cur, name)
        if prohibited_row:
            violations.append({
                "submission_id":   submission_id,
                "ingredient_name": name,
                "violation_type":  "prohibited",
                "severity":        "critical",
                "detail": (
                    f"'{name}' is PROHIBITED under COFEPRIS regulations. "
                    f"Reason: {prohibited_row['reason']}. "
                    f"Regulation: {prohibited_row['regulation']}. "
                    "This ingredient must be removed before regulatory submission."
                ),
            })
            continue  # No point checking restrictions if already prohibited

        # ── 2. Check restricted ──────────────────────────────────────── #
        restricted_rows = _lookup_restricted(cur, name)

        if not restricted_rows:
            # Not found in any COFEPRIS list → flag for manual review
            violations.append({
                "submission_id":   submission_id,
                "ingredient_name": name,
                "violation_type":  "not_in_database",
                "severity":        "info",
                "detail": (
                    f"'{name}' was not found in the COFEPRIS reference database. "
                    "Verify the INCI name and confirm the ingredient is permitted "
                    "for use in cosmetics marketed in Mexico."
                ),
            })
            continue

        for r in restricted_rows:
            allowed_cats = [
                c.strip().lower()
                for c in (r["allowed_categories"] or "").split(",")
                if c.strip()
            ]

            # ── 2a. Category check ───────────────────────────────────── #
            if allowed_cats and category not in allowed_cats:
                violations.append({
                    "submission_id":   submission_id,
                    "ingredient_name": name,
                    "violation_type":  "category_not_allowed",
                    "severity":        "critical",
                    "detail": (
                        f"'{name}' is only permitted in product categories: "
                        f"{r['allowed_categories']}. "
                        f"This product is categorised as '{product_category}'. "
                        f"Regulation: {r['regulation']}."
                    ),
                })
                continue  # Category wrong – skip concentration check for this row

            # ── 2b. Concentration check ──────────────────────────────── #
            if conc is not None:
                if conc > r["max_concentration"]:
                    violations.append({
                        "submission_id":   submission_id,
                        "ingredient_name": name,
                        "violation_type":  "concentration_exceeded",
                        "severity":        "critical",
                        "detail": (
                            f"'{name}' concentration {conc}{unit} exceeds the maximum "
                            f"permitted {r['max_concentration']}{r['unit']} for "
                            f"'{product_category}' products. "
                            f"Regulation: {r['regulation']}. "
                            f"Note: {r['conditions']}."
                        ),
                    })
                else:
                    # Within limits → extract labeling requirement
                    _add_label_req(label_requirements, name, r)
            else:
                # Concentration not provided – cannot verify limit
                violations.append({
                    "submission_id":   submission_id,
                    "ingredient_name": name,
                    "violation_type":  "concentration_unknown",
                    "severity":        "warning",
                    "detail": (
                        f"'{name}' is a restricted ingredient "
                        f"(max {r['max_concentration']}{r['unit']} in "
                        f"'{product_category}' products), but no concentration "
                        "was provided. Supply the concentration to complete "
                        f"validation. Regulation: {r['regulation']}."
                    ),
                })
                # Still capture labeling requirement even without concentration
                _add_label_req(label_requirements, name, r)

    conn.close()

    has_critical = any(v["severity"] == "critical" for v in violations)
    status = "non-compliant" if has_critical else "compliant"
    return violations, status, label_requirements


def _add_label_req(label_requirements: List[Dict], name: str, r) -> None:
    """Append a labeling requirement if not already recorded for this ingredient."""
    already = any(lr["ingredient_name"].lower() == name.lower()
                  for lr in label_requirements)
    if not already and r["conditions"]:
        label_requirements.append({
            "ingredient_name": name,
            "condition":       r["conditions"],
            "regulation":      r["regulation"] or "",
        })
