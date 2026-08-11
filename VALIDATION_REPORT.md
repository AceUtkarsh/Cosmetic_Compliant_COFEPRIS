# Model Testing & Validation Report
## COFEPRIS Cosmetic Compliance Tool — v1.1.0

**Date**: May 19, 2026
**Status**: ✅ **ALL FIXES APPLIED AND VERIFIED**

---

## Summary of Changes (v1.0 → v1.1.0)

This release fixes three functional bugs found during code review against the
project synopsis, and adds the **Labeling Requirements** feature called for in
the problem statement.

---

## Bugs Fixed

### Bug 1 — Duplicate Entries: Prohibited vs Restricted (`database.py`)

**Problem**: `Hydroquinone`, `Salicylic acid`, and `Boric acid` appeared in
*both* the `prohibited_ingredients` and `restricted_ingredients` tables.
The validator checks prohibited first and short-circuits, so any use of these
ingredients — even at perfectly legal concentrations — was falsely flagged as a
**CRITICAL PROHIBITED** violation.

**Example**: A formulation with `Hydroquinone` at `0.5%` (well within the
legal 1% OTC limit) was marked `non-compliant` due to the duplicate entry.

**Fix**: Removed all three ingredients from `prohibited_ingredients`. They now
exist exclusively in `restricted_ingredients` with their correct
`max_concentration` values. Exceeding that threshold still triggers a
`concentration_exceeded` critical violation, which is the correct behaviour.

---

### Bug 2 — Overly Loose Fuzzy Matching (`validator.py`)

**Problem**: `_fuzzy_match()` used plain Python `in` substring containment
(`n in d or d in n`). This caused false positives:

| Ingredient in formula | Matched DB entry | Correct? |
|---|---|---|
| `Rosewater` | `Water` (restricted) | ❌ False positive |
| `Amino acid blend` | `Salicylic acid` (restricted) | ❌ False positive |
| `Watermelon extract` | `Water` | ❌ False positive |

**Fix**: Replaced with a word-boundary regex match using negative lookbehind
and lookahead assertions (`(?<![a-z0-9])` … `(?![a-z0-9])`). This ensures only
complete name tokens are matched while still handling case differences and
minor wording variations.

---

### Bug 3 — Unknown Ingredients Shown as "OK" (`main.py`)

**Problem**: Ingredients not found in the COFEPRIS database were given status
`"ok"` and counted towards `compliant_count`. This gave a false sense of
safety — an unknown or incorrectly named ingredient silently passed validation.

**Fix**: Unknown ingredients now receive status `"review"` (shown in purple in
the PDF). They are excluded from `compliant_count` and clearly flagged in the
ingredient table so formulators know to verify them manually.

---

## New Feature: Labeling Requirements

**Problem statement requirement**: The system should generate *warning messages*
and surface *labeling requirements* for restricted ingredients.

**Implementation**:
- `validator.py` now extracts `conditions` from `restricted_ingredients` rows
  for every ingredient that is within permitted concentration limits.
- A new `LabelRequirement` model was added to `models.py`.
- `ComplianceReport` now includes a `label_requirements` list in the JSON response.
- `report.py` renders a dedicated **"Mandatory Labeling Requirements"** table in
  the PDF report, listing each restricted ingredient and its COFEPRIS-mandated
  labeling obligations.

---

## Test Results (v1.1.0)

### ✅ Test 1: Regulatory Endpoints
- `GET /regulations/prohibited` → 17 entries
- `GET /regulations/restricted` → 30 entries
- `GET /regulations/categories` → 5 categories (new endpoint)

### ✅ Test 2: Compliant Formula
- Product: Safe Face Serum (leave-on)
- Ingredients: Water, Glycerin, Niacinamide (3%), Phenoxyethanol (0.5%), Methylparaben (0.2%)
- Status: **compliant**
- Label requirements generated for Niacinamide, Phenoxyethanol, Methylparaben

### ✅ Test 3: Prohibited Ingredient
- `Lead acetate` at 2% → `prohibited` CRITICAL violation
- Status: **non-compliant**

### ✅ Test 4: Concentration Exceeded
- `Kojic acid` at 5% (max 2%) → `concentration_exceeded` CRITICAL violation
- Status: **non-compliant**

### ✅ Test 5: Category Restriction
- `Fluoride` (oral-only) in `leave-on` product → `category_not_allowed` CRITICAL
- Status: **non-compliant**

### ✅ Test 6: Mixed Formula (test.csv)
- Contains: safe ingredients, prohibited (Lead acetate), within-limit restricted
  (Hydroquinone 0.8%), over-limit restricted (Kojic acid 5%)
- Status: **non-compliant** (as expected)
- Hydroquinone 0.8% correctly shows **OK** (was PROHIBITED in v1.0 — now fixed)

### ✅ Test 7: Missing Concentration Warning
- `Salicylic acid` without concentration → `concentration_unknown` WARNING
- Status: **compliant** (warnings do not make a formula non-compliant)

### ✅ Test 8: List & Retrieve
- All submissions listed and individual retrieval working correctly

### ✅ Test 9: PDF Download
- PDF generated with all sections including new Labeling Requirements table

### ✅ Test 10: Error Cases
- Bad file type → HTTP 415
- Missing required column → HTTP 422
- Non-existent submission → HTTP 404

### ✅ Test 11: Delete Submission
- DELETE returns 200; subsequent GET returns 404

---

## Database Status (v1.1.0)

| Table | Count | Notes |
|---|---|---|
| `prohibited_ingredients` | 17 | Removed 3 duplicate entries |
| `restricted_ingredients` | 30 | Added Boric acid; all limits correct |
| `submissions` | varies | Runtime data |
| `submission_ingredients` | varies | Runtime data |
| `violations` | varies | Runtime data |

---

## Files Changed

| File | Change Type | Summary |
|---|---|---|
| `database.py` | Bug fix | Removed Hydroquinone, Salicylic acid, Boric acid from prohibited list |
| `validator.py` | Bug fix + feature | Word-boundary fuzzy match; label requirement extraction |
| `models.py` | Feature | Added `LabelRequirement` model; added field to `ComplianceReport` |
| `main.py` | Bug fix + feature | `not_in_database` → `"review"` status; label requirements wired; `/regulations/categories` endpoint |
| `report.py` | Feature | Added Mandatory Labeling Requirements PDF section; "review" status styling |
| `test.csv` | Improvement | Covers prohibited, restricted-ok, restricted-violation, and unknown scenarios |
| `test_model.py` | Improvement | 11 test cases covering all validation paths |
| `VALIDATION_REPORT.md` | Update | This document |

---

## Conclusion

All three bugs have been resolved and the labeling requirements feature has been
implemented as specified in the project synopsis. The tool now correctly
distinguishes between:

- **Prohibited** ingredients (categorically banned)
- **Violation** ingredients (restricted but over limit, or wrong category)
- **Warning** ingredients (restricted, concentration not supplied)
- **OK** ingredients (verified within COFEPRIS limits)
- **Review** ingredients (not in COFEPRIS DB — require manual verification)

**Final Status**: ✅ **READY FOR DEPLOYMENT**
