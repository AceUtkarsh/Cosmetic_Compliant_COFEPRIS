"""
test_model.py  –  Comprehensive API test suite for COFEPRIS Compliance Tool

Covers:
  1. Regulatory data endpoints (prohibited, restricted, categories)
  2. Compliant formula upload (all ingredients within limits)
  3. Non-compliant formula (prohibited ingredient)
  4. Non-compliant formula (concentration exceeded)
  5. Category restriction violation
  6. Mixed formula (main test.csv: multiple scenarios)
  7. List & retrieve submissions
  8. PDF download
  9. Delete submission
 10. Error cases (bad file type, missing column)
"""

import requests
import json
import csv
import os
from io import StringIO, BytesIO
from pathlib import Path

BASE_URL = "http://127.0.0.1:8000"

PASS = "✅ PASS"
FAIL = "❌ FAIL"
SEP  = "=" * 65


def hdr(title):
    print(f"\n{SEP}")
    print(f"  {title}")
    print(SEP)


# ── Test 1: Regulatory endpoints ─────────────────────────────────────────── #

def test_regulations():
    hdr("TEST 1: Regulatory Endpoints")

    for endpoint, label in [
        ("/regulations/prohibited", "Prohibited"),
        ("/regulations/restricted", "Restricted"),
        ("/regulations/categories", "Categories"),
    ]:
        try:
            resp = requests.get(f"{BASE_URL}{endpoint}")
            data = resp.json()
            if resp.status_code == 200:
                count = len(data) if isinstance(data, list) else len(data.get("categories", []))
                print(f"{PASS}  {label}: {count} entries  (HTTP {resp.status_code})")
            else:
                print(f"{FAIL}  {label}: HTTP {resp.status_code}")
        except Exception as e:
            print(f"{FAIL}  {label}: {e}")


# ── Test 2: Compliant formula ─────────────────────────────────────────────── #

def test_compliant_formula():
    hdr("TEST 2: Compliant Formula (leave-on)")

    csv_content = (
        "ingredient_name,concentration,unit\n"
        "Water,65,%\n"
        "Glycerin,5,%\n"
        "Niacinamide,3,%\n"       # restricted max 5% – within limit
        "Phenoxyethanol,0.5,%\n"  # restricted max 1% – within limit
        "Methylparaben,0.2,%\n"   # restricted max 0.4% – within limit
    )

    try:
        resp = requests.post(
            f"{BASE_URL}/submissions/upload",
            files={"file": ("compliant.csv", csv_content)},
            data={"product_name": "Safe Face Serum", "product_category": "leave-on"},
        )
        r = resp.json()
        status = r.get("overall_status")
        ok = status == "compliant"
        print(f"{'✅' if ok else '❌'}  Overall status: {status}")
        print(f"   Total: {r.get('total_ingredients')} | Compliant: {r.get('compliant_count')} "
              f"| Violations: {r.get('violation_count')} | Warnings: {r.get('warning_count')}")

        label_reqs = r.get("label_requirements", [])
        print(f"   Label requirements: {len(label_reqs)}")
        for lr in label_reqs:
            print(f"     → {lr['ingredient_name']}: {lr['condition'][:60]}...")

        if r.get("violations"):
            for v in r["violations"]:
                print(f"     [{v['severity'].upper()}] {v['ingredient_name']}: {v['violation_type']}")

        return r.get("submission_id")
    except Exception as e:
        print(f"{FAIL}  {e}")
        return None


# ── Test 3: Prohibited ingredient ────────────────────────────────────────── #

def test_prohibited():
    hdr("TEST 3: Prohibited Ingredient (Lead acetate)")

    csv_content = (
        "ingredient_name,concentration,unit\n"
        "Water,70,%\n"
        "Lead acetate,2,%\n"    # PROHIBITED
        "Glycerin,3,%\n"
    )

    try:
        resp = requests.post(
            f"{BASE_URL}/submissions/upload",
            files={"file": ("prohibited_test.csv", csv_content)},
            data={"product_name": "Test Cream", "product_category": "leave-on"},
        )
        r = resp.json()
        status = r.get("overall_status")
        expected_non = status == "non-compliant"
        has_prohibited = any(
            v["violation_type"] == "prohibited" for v in r.get("violations", [])
        )
        print(f"{'✅' if expected_non else '❌'}  Overall: {status} (expected non-compliant)")
        print(f"{'✅' if has_prohibited else '❌'}  Prohibited violation detected: {has_prohibited}")

        for v in r.get("violations", []):
            if v["severity"] == "critical":
                print(f"     [CRITICAL] {v['ingredient_name']}: {v['violation_type']}")
    except Exception as e:
        print(f"{FAIL}  {e}")


# ── Test 4: Concentration exceeded ───────────────────────────────────────── #

def test_concentration_exceeded():
    hdr("TEST 4: Concentration Exceeded (Kojic acid > 2%)")

    csv_content = (
        "ingredient_name,concentration,unit\n"
        "Water,60,%\n"
        "Kojic acid,5,%\n"     # max is 2% – VIOLATION
        "Glycerin,4,%\n"
    )

    try:
        resp = requests.post(
            f"{BASE_URL}/submissions/upload",
            files={"file": ("conc_exceeded.csv", csv_content)},
            data={"product_name": "Brightening Cream", "product_category": "leave-on"},
        )
        r = resp.json()
        has_conc_viol = any(
            v["violation_type"] == "concentration_exceeded" for v in r.get("violations", [])
        )
        print(f"{'✅' if r.get('overall_status') == 'non-compliant' else '❌'}  "
              f"Overall: {r.get('overall_status')}")
        print(f"{'✅' if has_conc_viol else '❌'}  Concentration violation detected: {has_conc_viol}")
        for v in r.get("violations", []):
            if v["violation_type"] == "concentration_exceeded":
                print(f"     Detail: {v['detail'][:80]}...")
    except Exception as e:
        print(f"{FAIL}  {e}")


# ── Test 5: Category restriction ─────────────────────────────────────────── #

def test_category_restriction():
    hdr("TEST 5: Category Restriction (Fluoride in leave-on)")

    csv_content = (
        "ingredient_name,concentration,unit\n"
        "Water,75,%\n"
        "Fluoride,0.1,%\n"     # allowed only in 'oral' – VIOLATION for leave-on
        "Glycerin,5,%\n"
    )

    try:
        resp = requests.post(
            f"{BASE_URL}/submissions/upload",
            files={"file": ("category_test.csv", csv_content)},
            data={"product_name": "Face Moisturiser", "product_category": "leave-on"},
        )
        r = resp.json()
        has_cat_viol = any(
            v["violation_type"] == "category_not_allowed" for v in r.get("violations", [])
        )
        print(f"{'✅' if r.get('overall_status') == 'non-compliant' else '❌'}  "
              f"Overall: {r.get('overall_status')}")
        print(f"{'✅' if has_cat_viol else '❌'}  Category violation detected: {has_cat_viol}")
        for v in r.get("violations", []):
            if v["violation_type"] == "category_not_allowed":
                print(f"     Detail: {v['detail'][:80]}...")
    except Exception as e:
        print(f"{FAIL}  {e}")


# ── Test 6: Full test.csv (mixed scenarios) ──────────────────────────────── #

def test_mixed_formula():
    hdr("TEST 6: Mixed Formula (test.csv – multiple scenarios)")

    try:
        with open("test.csv", "r") as f:
            csv_content = f.read()

        resp = requests.post(
            f"{BASE_URL}/submissions/upload",
            files={"file": ("test.csv", csv_content)},
            data={"product_name": "Mixed Test Product", "product_category": "leave-on"},
        )
        r = resp.json()
        print(f"   Overall: {r.get('overall_status')}")
        print(f"   Total: {r.get('total_ingredients')} | Compliant: {r.get('compliant_count')} "
              f"| Violations: {r.get('violation_count')} | Warnings: {r.get('warning_count')}")
        print(f"\n   Ingredient statuses:")
        for ing in r.get("ingredients", []):
            print(f"     {ing['ingredient_name']:<30} {ing.get('concentration','N/A'):<8} → {ing['status']}")

        print(f"\n   Violations ({r.get('violation_count')} critical):")
        for v in r.get("violations", []):
            if v["severity"] == "critical":
                print(f"     [CRITICAL] {v['ingredient_name']}: {v['violation_type']}")

        print(f"\n   Label requirements ({len(r.get('label_requirements', []))}):")
        for lr in r.get("label_requirements", []):
            print(f"     {lr['ingredient_name']}: {lr['condition'][:70]}...")

        print(f"\n   Summary: {r.get('summary')[:120]}...")
        return r.get("submission_id")
    except Exception as e:
        print(f"{FAIL}  {e}")
        return None


# ── Test 7: Missing concentration (warning) ──────────────────────────────── #

def test_missing_concentration():
    hdr("TEST 7: Missing Concentration for Restricted Ingredient")

    csv_content = (
        "ingredient_name\n"
        "Water\n"
        "Salicylic acid\n"    # restricted – no concentration provided
        "Glycerin\n"
    )

    try:
        resp = requests.post(
            f"{BASE_URL}/submissions/upload",
            files={"file": ("no_conc.csv", csv_content)},
            data={"product_name": "BHA Toner", "product_category": "leave-on"},
        )
        r = resp.json()
        has_warning = any(
            v["violation_type"] == "concentration_unknown" for v in r.get("violations", [])
        )
        print(f"{'✅' if r.get('overall_status') == 'compliant' else '❌'}  "
              f"Overall: {r.get('overall_status')} (still compliant without concentration)")
        print(f"{'✅' if has_warning else '❌'}  concentration_unknown warning raised: {has_warning}")
    except Exception as e:
        print(f"{FAIL}  {e}")


# ── Test 8: List & retrieve submissions ──────────────────────────────────── #

def test_list_and_get(sub_id):
    hdr(f"TEST 8: List & Retrieve Submissions (ID {sub_id})")

    try:
        resp = requests.get(f"{BASE_URL}/submissions")
        data = resp.json()
        print(f"{'✅' if resp.status_code == 200 else '❌'}  List: {len(data)} total submissions")

        if sub_id:
            resp2 = requests.get(f"{BASE_URL}/submissions/{sub_id}")
            r2 = resp2.json()
            print(f"{'✅' if resp2.status_code == 200 else '❌'}  "
                  f"Get #{sub_id}: {r2.get('product_name')} → {r2.get('overall_status')}")
    except Exception as e:
        print(f"{FAIL}  {e}")


# ── Test 9: PDF download ──────────────────────────────────────────────────── #

def test_pdf_download(sub_id):
    hdr(f"TEST 9: PDF Download (Submission {sub_id})")

    if not sub_id:
        print("   Skipped – no submission ID available")
        return

    try:
        # Create pdf_reports directory if it doesn't exist
        pdf_dir = Path("pdf_reports")
        pdf_dir.mkdir(exist_ok=True)
        
        resp = requests.get(f"{BASE_URL}/submissions/{sub_id}/pdf")
        if resp.status_code == 200 and resp.headers.get("content-type") == "application/pdf":
            fname = pdf_dir / f"report_{sub_id}.pdf"
            with open(fname, "wb") as f:
                f.write(resp.content)
            abs_path = fname.resolve()
            print(f"{PASS}  PDF saved: {abs_path}  ({len(resp.content):,} bytes)")
        else:
            print(f"{FAIL}  HTTP {resp.status_code}")
    except Exception as e:
        print(f"{FAIL}  {e}")


# ── Test 10: Error handling ───────────────────────────────────────────────── #

def test_error_cases():
    hdr("TEST 10: Error Cases")

    # Bad file type
    try:
        resp = requests.post(
            f"{BASE_URL}/submissions/upload",
            files={"file": ("formula.txt", "some text")},
            data={"product_name": "Bad Upload", "product_category": "leave-on"},
        )
        ok = resp.status_code == 415
        print(f"{'✅' if ok else '❌'}  Bad file type → HTTP {resp.status_code} (expected 415)")
    except Exception as e:
        print(f"{FAIL}  {e}")

    # Missing ingredient_name column
    bad_csv = "chemical,amount\nwater,60\n"
    try:
        resp = requests.post(
            f"{BASE_URL}/submissions/upload",
            files={"file": ("bad_cols.csv", bad_csv)},
            data={"product_name": "Bad Cols", "product_category": "leave-on"},
        )
        ok = resp.status_code == 422
        print(f"{'✅' if ok else '❌'}  Missing column → HTTP {resp.status_code} (expected 422)")
    except Exception as e:
        print(f"{FAIL}  {e}")

    # 404 on non-existent submission
    try:
        resp = requests.get(f"{BASE_URL}/submissions/99999")
        ok = resp.status_code == 404
        print(f"{'✅' if ok else '❌'}  Non-existent ID → HTTP {resp.status_code} (expected 404)")
    except Exception as e:
        print(f"{FAIL}  {e}")


# ── Test 11: Delete submission ───────────────────────────────────────────── #

def test_delete(sub_id):
    hdr(f"TEST 11: Delete Submission (ID {sub_id})")

    if not sub_id:
        print("   Skipped – no submission ID")
        return

    try:
        resp = requests.delete(f"{BASE_URL}/submissions/{sub_id}")
        ok = resp.status_code == 200
        print(f"{'✅' if ok else '❌'}  DELETE → HTTP {resp.status_code}")

        # Verify it's gone
        resp2 = requests.get(f"{BASE_URL}/submissions/{sub_id}")
        gone = resp2.status_code == 404
        print(f"{'✅' if gone else '❌'}  Confirm deleted → HTTP {resp2.status_code} (expected 404)")
    except Exception as e:
        print(f"{FAIL}  {e}")


# ── Runner ────────────────────────────────────────────────────────────────── #

if __name__ == "__main__":
    print("\nCOFEPRIS Compliance Tool  –  Full Test Suite")
    print("=" * 65)

    test_regulations()
    test_compliant_formula()
    test_prohibited()
    test_concentration_exceeded()
    test_category_restriction()
    mixed_id = test_mixed_formula()
    test_missing_concentration()
    test_list_and_get(mixed_id)
    test_pdf_download(mixed_id)
    test_error_cases()
    test_delete(mixed_id)

    print(f"\n{SEP}")
    print("  TEST RUN COMPLETE")
    print(SEP)
