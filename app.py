"""
VetDose Pro - Veterinary Drug Dosage Calculator
Based on Plumb's Veterinary Drug Handbook, 10th Edition

Backend: Flask (drug data only; the dose calculation runs in static/calc.js)
Author: Dr. Mahdiyar Ramzgooyan
"""

import json
import mimetypes
import os
import re
from flask import Flask, render_template, jsonify

from default_doses import load_default_doses
from exotic import Reference

# Windows Python may not know .webp (the animal photos); serve them as images everywhere
mimetypes.add_type("image/webp", ".webp")

app = Flask(__name__)

# ---------------------------------------------------------------------------
# Load drug database once at startup
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.path.join(BASE_DIR, "data", "drugs.json")
DOSE_FILES = [os.path.join(BASE_DIR, "data", name)
              for name in ("default_doses.csv", "other_doses.csv")]

with open(DATA_PATH, encoding="utf-8") as f:
    DRUGS = json.load(f)

# Second reference (exotic pets), see exotic.py
EXOTIC = Reference(os.path.join(BASE_DIR, "data", "exotic.json"))

# Persian labels for species
SPECIES_FA = {
    "DOGS": "سگ",
    "CATS": "گربه",
    "DOGS & CATS": "سگ و گربه",
    "HORSES": "اسب",
    "CATTLE": "گاو",
    "RABBITS": "خرگوش",
    "BIRDS": "پرنده",
    "REPTILES": "خزنده",
    "FERRETS": "راسو (فرت)",
    "SWINE": "خوک",
    "PIGS": "خوک",
    "SHEEP": "گوسفند",
    "GOATS": "بز",
    "SMALL MAMMALS": "پستانداران کوچک",
    "PRIMATES": "پستانداران نخستی",
    "ALL": "همه‌ی گونه‌ها",
}

SPECIES_EMOJI = {
    "DOGS": "🐕", "CATS": "🐈", "DOGS & CATS": "🐕🐈", "HORSES": "🐎",
    "CATTLE": "🐄", "RABBITS": "🐇", "BIRDS": "🦜", "REPTILES": "🦎",
    "FERRETS": "🦦", "SWINE": "🐖", "PIGS": "🐖", "SHEEP": "🐑",
    "GOATS": "🐐", "SMALL MAMMALS": "🐹", "PRIMATES": "🐒", "ALL": "🐾",
}

# Entries of drugs.json known to hold wrong or incomplete text. The text stays; the page says so,
# and the calculator gets no numbers from it (only for the listed species, if "species" is given).
# Drop an entry from here once vet-approved rows replace its text. Currently none.
DATA_NOTICES = {}

def withheld(name, species):
    """True if the calculator must get no numbers for this species of this entry."""
    notice = DATA_NOTICES.get(name)
    return bool(notice) and species in notice.get("species", (species,))


# Book doses per dosing interval. Visitors only get vet-approved rows;
# VETDOSE_SHOW_DRAFTS=1 (local review) also shows the unapproved ones, labelled.
SHOW_DRAFTS = os.environ.get("VETDOSE_SHOW_DRAFTS") == "1"
BOOK_DOSES = {}
for path in DOSE_FILES:
    for key, doses in load_default_doses(path, DRUGS, include_drafts=SHOW_DRAFTS).items():
        BOOK_DOSES.setdefault(key, []).extend(doses)


def book_warnings(text):
    """WARNING / CAUTION / label-dose notes of one species section, shown by the calculator."""
    flat = re.sub(r"\s+", " ", text)
    return [m.strip() for m in re.findall(r"(?:WARNING:|CAUTION:|NOTE:(?=\s*The label dosage))\s*(.{10,400}?\.(?=[\d,]*(?:\s|$))(?:[\d,]*\s(?!NOTE|WARNING|CAUTION)[A-Z].{5,200}?\.(?=[\d,]*(?:\s|$)))?)", flat)]

# Build a lightweight index for autocomplete (name + class + species available)
DRUG_INDEX = []
for name, d in DRUGS.items():
    species = list(d.get("species", {}).keys())
    DRUG_INDEX.append({
        "name": name,
        "drug_class": d.get("drug_class"),
        "species": species,
        "has_dose": any((name, s) in BOOK_DOSES for s in species if not withheld(name, s)),
    })
DRUG_INDEX.sort(key=lambda x: x["name"].lower())


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.route("/sw.js")
def service_worker():
    """Serve service worker from root for correct scope"""
    from flask import send_from_directory
    response = send_from_directory("static", "sw.js")
    response.headers["Content-Type"] = "application/javascript"
    response.headers["Service-Worker-Allowed"] = "/"
    return response


@app.route("/manifest.json")
def manifest():
    """Serve manifest from root"""
    from flask import send_from_directory
    return send_from_directory("static", "manifest.json",
                               mimetype="application/manifest+json")


@app.route("/health")
def health():
    """Tiny keep-alive target for the uptime monitor (no template, no data)"""
    return "ok", 200, {"Cache-Control": "no-store"}


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/drugs")
def api_drugs():
    """Return the full drug index for autocomplete."""
    return jsonify(DRUG_INDEX)


@app.route("/api/drug/<path:name>")
def api_drug(name):
    """Return full data for a single drug, with Persian species labels attached."""
    d = DRUGS.get(name)
    if not d:
        return jsonify({"error": "not found"}), 404

    notice = DATA_NOTICES.get(name)
    species_out = []
    for sp, sd in d.get("species", {}).items():
        species_out.append({
            "key": sp,
            "label_fa": SPECIES_FA.get(sp, sp.title()),
            "label_en": "All species" if sp == "ALL" else sp.title(),
            "emoji": SPECIES_EMOJI.get(sp, "🐾"),
            "text": sd["text"],
            "book_doses": [] if withheld(name, sp) else BOOK_DOSES.get((name, sp), []),
            "warnings": book_warnings(sd["text"]),
        })

    return jsonify({
        "name": name,
        "data_notice": notice and {"fa": notice["fa"], "en": notice["en"]},
        "drug_class": d.get("drug_class"),
        "general_note": d.get("general_note", ""),
        "species": species_out,
        "adverse": d.get("adverse"),
        "precautions": d.get("precautions"),
    })


@app.route("/api/exotic/drugs")
def api_exotic_drugs():
    return jsonify(EXOTIC.index)


@app.route("/api/exotic/drug/<path:name>")
def api_exotic_drug(name):
    drug = EXOTIC.drug(name)
    if drug is None:
        return jsonify({"error": "not found"}), 404
    return jsonify(drug)


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
