"""
database.py
Sets up the SQLite database and seeds COFEPRIS regulatory reference data.

Tables:
  - prohibited_ingredients   : ingredients fully banned at ALL concentrations
  - restricted_ingredients   : ingredients allowed only under defined conditions
  - submissions              : every uploaded formula batch
  - submission_ingredients   : parsed ingredient rows per submission
  - violations               : detected violations per submission

FIX: Removed duplicate entries that appeared in BOTH prohibited AND restricted
lists (Hydroquinone, Salicylic acid, Boric acid). These are concentration-
dependent restrictions and belong ONLY in restricted_ingredients, where the
max_concentration limit correctly enforces the legal threshold.
"""

import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "cofepris.db")


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_connection()
    cur = conn.cursor()

    # ------------------------------------------------------------------ #
    #  Schema                                                              #
    # ------------------------------------------------------------------ #
    cur.executescript("""
    CREATE TABLE IF NOT EXISTS prohibited_ingredients (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        name        TEXT    NOT NULL UNIQUE COLLATE NOCASE,
        cas_number  TEXT,
        reason      TEXT,
        regulation  TEXT
    );

    CREATE TABLE IF NOT EXISTS restricted_ingredients (
        id                  INTEGER PRIMARY KEY AUTOINCREMENT,
        name                TEXT    NOT NULL COLLATE NOCASE,
        cas_number          TEXT,
        max_concentration   REAL    NOT NULL,
        unit                TEXT    DEFAULT '%',
        allowed_categories  TEXT,
        conditions          TEXT,
        regulation          TEXT
    );

    CREATE TABLE IF NOT EXISTS submissions (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        filename        TEXT,
        product_name    TEXT,
        product_category TEXT,
        submitted_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
        status          TEXT    DEFAULT 'pending'
    );

    CREATE TABLE IF NOT EXISTS submission_ingredients (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        submission_id   INTEGER NOT NULL REFERENCES submissions(id),
        ingredient_name TEXT    NOT NULL,
        concentration   REAL,
        unit            TEXT    DEFAULT '%'
    );

    CREATE TABLE IF NOT EXISTS violations (
        id                  INTEGER PRIMARY KEY AUTOINCREMENT,
        submission_id       INTEGER NOT NULL REFERENCES submissions(id),
        ingredient_name     TEXT,
        violation_type      TEXT,
        severity            TEXT,
        detail              TEXT
    );
    """)

    # ------------------------------------------------------------------ #
    #  Seed: Prohibited Ingredients                                        #
    #                                                                      #
    #  RULE: Only categorically banned substances belong here.             #
    #  Concentration-limited substances (Hydroquinone, Salicylic acid,     #
    #  Boric acid) have been REMOVED from this list and placed exclusively #
    #  in restricted_ingredients with the correct max_concentration limit. #
    # ------------------------------------------------------------------ #
    prohibited = [
        ("Mercury",            "7439-97-6",  "Heavy metal – toxic to kidneys and CNS",           "NOM-141-SSA1-2012 Annex A"),
        ("Mercury compounds",  None,         "All mercury compounds prohibited in cosmetics",     "NOM-141-SSA1-2012 Annex A"),
        ("Lead acetate",       "301-04-2",   "Systemic toxicity; confirmed carcinogen",           "NOM-141-SSA1-2012"),
        ("Arsenic compounds",  None,         "Carcinogenic and highly toxic – all forms",         "COFEPRIS Circular 2018"),
        ("Formaldehyde",       "50-00-0",    "Carcinogen (IARC Group 1); potent skin sensitizer", "NOM-141-SSA1-2012"),
        ("Bithionol",          "97-18-7",    "Photocontact sensitizer – banned in all cosmetics", "NOM-141-SSA1-2012"),
        ("Chloroform",         "67-66-3",    "Hepatotoxic; confirmed carcinogen",                 "NOM-141-SSA1-2012"),
        ("Dioxane",            "123-91-1",   "Probable carcinogen; banned as solvent/impurity",   "COFEPRIS Guideline"),
        ("Methanol",           "67-56-1",    "Neurotoxic; banned as denaturant in cosmetics",     "NOM-141-SSA1-2012"),
        ("Nitrosamines",       None,         "Carcinogenic N-nitroso compounds – all forms",      "NOM-141-SSA1-2012"),
        ("Selenium sulfide",   "7488-56-4",  "Toxic; not permitted for general cosmetic use",     "COFEPRIS"),
        ("Beryllium",          "7440-41-7",  "Confirmed carcinogen; prohibited in all cosmetics", "NOM-141-SSA1-2012"),
        ("Cadmium",            "7440-43-9",  "Heavy metal; confirmed carcinogen",                 "COFEPRIS 2019"),
        ("Testosterone",       "58-22-0",    "Hormone; classified as prescription drug only",     "COFEPRIS"),
        ("Retinoic acid",      "302-79-4",   "Prescription drug; banned OTC at any concentration","COFEPRIS"),
        ("Dihydroxyacetone",   "96-26-4",    "Prohibited in spray/aerosol products near mouth/eyes","COFEPRIS 2020"),
        ("Thioglycolic acid",  "68-11-1",    "Banned in general cosmetics; restricted-use only",  "NOM-141-SSA1-2012"),
    ]

    cur.executemany(
        "INSERT OR IGNORE INTO prohibited_ingredients (name, cas_number, reason, regulation) "
        "VALUES (?,?,?,?)",
        prohibited
    )

    # ------------------------------------------------------------------ #
    #  Seed: Restricted Ingredients                                        #
    #                                                                      #
    #  Hydroquinone, Salicylic acid, and Boric acid now appear ONLY here.  #
    #  The max_concentration field enforces the legal threshold; exceeding #
    #  it triggers a critical violation in the validator.                  #
    # ------------------------------------------------------------------ #
    restricted = [
        # (name, cas, max_conc, unit, allowed_categories, conditions, regulation)

        # Skin-lightening agents
        ("Hydroquinone",        "123-31-9",  1.0,  "%", "leave-on",
         "Max 1% OTC; requires prescription above 1%. Mandatory declaration on label. "
         "Do not apply to large body surface areas. Avoid eye contact.",
         "NOM-141-SSA1-2012"),
        ("Kojic acid",          "501-30-4",  2.0,  "%", "leave-on,rinse-off",
         "Declare concentration on label. Avoid use on broken or irritated skin.",
         "COFEPRIS Guideline"),

        # Exfoliants / AHAs / BHA
        ("Salicylic acid",      "69-72-7",   2.0,  "%", "leave-on,rinse-off",
         "Not for use in children under 3 years. pH must be stated on label. "
         "Add sun protection advisory to labeling.",
         "NOM-141-SSA1-2012"),
        ("Alpha hydroxy acids", "",         10.0,  "%", "leave-on,rinse-off",
         "Formulation pH must be >= 3.5. Mandatory sun protection warning on label.",
         "NOM-141-SSA1-2012"),
        ("Glycolic acid",       "79-14-1",  10.0,  "%", "leave-on,rinse-off",
         "pH >= 3.5 required. Sunscreen statement mandatory on label.",
         "NOM-141-SSA1-2012"),
        ("Lactic acid",         "50-21-5",  10.0,  "%", "leave-on,rinse-off",
         "pH >= 3.5 required. Sunscreen statement mandatory on label.",
         "NOM-141-SSA1-2012"),

        # Retinoids
        ("Retinol",             "68-26-8",   0.3,  "%", "leave-on,rinse-off",
         "Not for children under 3 years. Avoid eye area. "
         "Sun protection advisory recommended on label.",
         "NOM-141-SSA1-2012"),
        ("Retinyl palmitate",   "79-81-2",   0.3,  "%", "leave-on,rinse-off",
         "Not for children under 3 years. Sun protection advisory recommended.",
         "NOM-141-SSA1-2012"),

        # Antiseptics / OTC actives
        ("Benzoyl peroxide",    "94-36-0",  10.0,  "%", "leave-on",
         "Acne treatment products only. Mandatory warning label required. "
         "Instruct to keep away from eyes and mucous membranes.",
         "COFEPRIS OTC"),
        ("Hydrogen peroxide",   "7722-84-1",12.0,  "%", "rinse-off",
         "Teeth-whitening or hair-bleach use only. "
         "Mandatory safety warning required on label.",
         "COFEPRIS"),
        ("Benzalkonium chloride","8001-54-5", 0.1, "%", "rinse-off",
         "Not permitted in eye products or leave-on formulations. "
         "Skin irritant warning required.",
         "NOM-141-SSA1-2012"),
        ("Chlorhexidine",       "55-56-1",   0.5,  "%", "oral,rinse-off",
         "Limited use. Avoid ingestion. State dilution instructions on label.",
         "COFEPRIS"),
        ("Triclosan",           "3380-34-5", 0.3,  "%", "oral,rinse-off",
         "Permitted only in toothpaste, deodorant, and hand-wash. Declare on label.",
         "COFEPRIS 2020"),
        ("Resorcinol",          "108-46-3",  0.5,  "%", "rinse-off",
         "Hair dye products only. Mandatory warning label required.",
         "NOM-141-SSA1-2012"),
        ("P-phenylenediamine",  "106-50-3",  2.0,  "%", "rinse-off",
         "Hair dye products only. Mandatory patch-test warning required on label.",
         "NOM-141-SSA1-2012"),

        # Preservatives
        ("Phenoxyethanol",      "122-99-6",  1.0,  "%", "leave-on,rinse-off,eye",
         "Avoid in products for children under 3 years. Declare on label.",
         "NOM-141-SSA1-2012"),
        ("Parabens (total)",    "",          0.8,  "%", "leave-on,rinse-off",
         "Individual paraben <= 0.4%; total paraben mixture <= 0.8%. "
         "Do not use in products for infants under 3 years.",
         "NOM-141-SSA1-2012"),
        ("Methylparaben",       "99-76-3",   0.4,  "%", "leave-on,rinse-off",
         "Counts towards total paraben limit (0.8% max total). Declare on label.",
         "NOM-141-SSA1-2012"),
        ("Propylparaben",       "94-13-3",   0.4,  "%", "leave-on,rinse-off",
         "Counts towards total paraben limit (0.8% max total). Declare on label.",
         "NOM-141-SSA1-2012"),
        ("DMDM hydantoin",      "116-25-6",  0.6,  "%", "rinse-off",
         "Formaldehyde-releasing preservative. Mandatory declaration on label "
         "as 'releases formaldehyde'.",
         "NOM-141-SSA1-2012"),
        ("Imidazolidinyl urea", "39236-46-9",0.6,  "%", "leave-on,rinse-off",
         "Formaldehyde-releasing preservative. Mandatory declaration on label "
         "as 'releases formaldehyde'.",
         "NOM-141-SSA1-2012"),

        # Oral care
        ("Fluoride",            "7681-49-4", 0.15, "%", "oral",
         "Toothpaste and mouthwash only. Child safety warning required. "
         "'Do not swallow' must appear on label.",
         "NOM-141-SSA1-2012"),

        # Sunscreen actives
        ("Titanium dioxide",    "13463-67-7",25.0, "%", "leave-on,rinse-off",
         "Non-nano particle form strongly preferred. "
         "Label as sunscreen active if SPF claim is made.",
         "NOM-141-SSA1-2012"),
        ("Zinc oxide",          "1314-13-2", 25.0, "%", "leave-on,rinse-off",
         "Non-nano particle form strongly preferred. "
         "Label as sunscreen active if SPF claim is made.",
         "NOM-141-SSA1-2012"),

        # Cosmetic actives
        ("Niacinamide",         "98-92-0",   5.0,  "%", "leave-on,rinse-off",
         "Generally well-tolerated. Caution above 5% – potential flushing reaction "
         "in sensitive individuals. Declare concentration on label.",
         "COFEPRIS"),
        ("Ascorbic acid",       "50-81-7",   20.0, "%", "leave-on,rinse-off",
         "Stable pH-controlled formulation required. Declare concentration on label.",
         "COFEPRIS"),
        ("Caffeine",            "58-08-2",   3.0,  "%", "leave-on,rinse-off",
         "Cosmetic claim only; no drug or therapeutic claims permitted.",
         "COFEPRIS"),

        # Solvents / Alcohols
        ("Ethanol",             "64-17-5",   70.0, "%", "leave-on,rinse-off,oral",
         "Denaturant required for leave-on products above 25%. Declare on label.",
         "NOM-141-SSA1-2012"),
        ("Isopropyl alcohol",   "67-63-0",   70.0, "%", "rinse-off",
         "Not for prolonged skin contact. Declare solvent on label.",
         "COFEPRIS"),

        # Boron compounds (previously misplaced in prohibited)
        ("Boric acid",          "10043-35-3", 5.0, "%", "rinse-off",
         "Max 5% in rinse-off products only. Not for children under 3 years. "
         "Not for use on broken skin. Warn on label.",
         "NOM-141-SSA1-2012"),
    ]

    cur.executemany(
        "INSERT OR IGNORE INTO restricted_ingredients "
        "(name, cas_number, max_concentration, unit, allowed_categories, conditions, regulation) "
        "VALUES (?,?,?,?,?,?,?)",
        restricted
    )

    conn.commit()
    conn.close()
    print("[DB] Database initialised and seeded successfully.")


if __name__ == "__main__":
    init_db()
