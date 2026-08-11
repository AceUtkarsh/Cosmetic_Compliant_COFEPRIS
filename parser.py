"""
modules/parser.py  –  Formula Upload & Ingredient Parsing Module

Accepts:
  - CSV  : columns  ingredient_name, concentration, unit  (unit optional)
  - XLSX : same column layout

Returns a list of dicts ready for validation.
"""

import io
import re
from typing import List, Dict, Any

import pandas as pd


REQUIRED_COLUMN = "ingredient_name"
OPTIONAL_COLUMNS = ["concentration", "unit"]

COLUMN_ALIASES = {
    # ingredient name aliases
    "ingredient":          "ingredient_name",
    "ingredient name":     "ingredient_name",
    "inci name":           "ingredient_name",
    "inci":                "ingredient_name",
    "component":           "ingredient_name",
    "substance":           "ingredient_name",
    "chemical name":       "ingredient_name",
    "name":                "ingredient_name",
    # concentration aliases
    "conc":                "concentration",
    "conc.":               "concentration",
    "concentration (%)":   "concentration",
    "amount":              "concentration",
    "percentage":          "concentration",
    "%":                   "concentration",
    "level":               "concentration",
    # unit aliases
    "units":               "unit",
    "measure":             "unit",
}


def _normalise_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Lower-case and alias column headers."""
    df.columns = [c.strip().lower() for c in df.columns]
    df.rename(columns=COLUMN_ALIASES, inplace=True)
    return df


def _clean_concentration(val: Any) -> float | None:
    """Convert '1.5%', '1,5', '  2 ' etc. to float or None."""
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    s = str(val).strip().replace(",", ".").replace("%", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def parse_csv(file_bytes: bytes, filename: str) -> List[Dict]:
    """Parse a CSV file and return a list of ingredient dicts."""
    try:
        df = pd.read_csv(io.BytesIO(file_bytes))
    except Exception as exc:
        raise ValueError(f"Cannot parse CSV '{filename}': {exc}")
    return _extract_ingredients(df, filename)


def parse_xlsx(file_bytes: bytes, filename: str) -> List[Dict]:
    """Parse an XLSX file and return a list of ingredient dicts."""
    try:
        df = pd.read_excel(io.BytesIO(file_bytes))
    except Exception as exc:
        raise ValueError(f"Cannot parse XLSX '{filename}': {exc}")
    return _extract_ingredients(df, filename)


def _extract_ingredients(df: pd.DataFrame, filename: str) -> List[Dict]:
    df = _normalise_columns(df)

    if REQUIRED_COLUMN not in df.columns:
        raise ValueError(
            f"File '{filename}' must contain an 'ingredient_name' column "
            f"(or an alias). Found columns: {list(df.columns)}"
        )

    # Add missing optional columns
    if "concentration" not in df.columns:
        df["concentration"] = None
    if "unit" not in df.columns:
        df["unit"] = "%"

    results = []
    for _, row in df.iterrows():
        name = str(row["ingredient_name"]).strip()
        if not name or name.lower() in ("nan", "none", ""):
            continue

        conc = _clean_concentration(row.get("concentration"))
        unit = str(row.get("unit", "%")).strip() if row.get("unit") else "%"
        if unit.lower() in ("nan", "none", ""):
            unit = "%"

        results.append({
            "ingredient_name": name,
            "concentration":   conc,
            "unit":            unit,
        })

    if not results:
        raise ValueError(f"No valid ingredient rows found in '{filename}'.")

    return results