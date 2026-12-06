"""
VetDose Pro - Veterinary Drug Dosage Calculator
Based on Plumb's Veterinary Drug Handbook, 10th Edition

Backend: Flask (drug data only; the dose calculation runs in static/calc.js)
Author: Dr. Mahdiyar Ramzgooyan
"""

import json
import os
import re
from flask import Flask, render_template, jsonify

from default_doses import load_default_doses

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
}

SPECIES_EMOJI = {
    "DOGS": "🐕", "CATS": "🐈", "DOGS & CATS": "🐕🐈", "HORSES": "🐎",
    "CATTLE": "🐄", "RABBITS": "🐇", "BIRDS": "🦜", "REPTILES": "🦎",
    "FERRETS": "🦦", "SWINE": "🐖", "PIGS": "🐖", "SHEEP": "🐑",
    "GOATS": "🐐", "SMALL MAMMALS": "🐹", "PRIMATES": "🐒",
}

# Entries of drugs.json known to hold wrong or incomplete text. The text stays; the page says so,
# and the calculator gets no numbers from it (only for the listed species, if "species" is given).
# Drop an entry from here once vet-approved rows replace its text.
DATA_NOTICES = {
    "Acepromazine": {
        "species": ("DOGS", "CATS"),
        "fa": "هشدار برای سگ و گربه: ماشین‌حساب برای این دو گونه عددی نمی‌دهد. در عددهای گربه خطا بود (دوز داروی دیگر "
              "و دوز سگ) و برای سگ فقط دوز برچسبی (label) آمده بود که خود کتاب آن را ۱۰ تا ۱۰۰ برابر (یا بیشتر) بالاتر از "
              "نیاز اغلب موارد می‌داند و دوزهای کمتر extra-label را قویاً توصیه می‌کند. دوزها را در متن بخش گربه "
              "(قسمت مشترک DOGS & CATS) یا در خود کتاب (ویرایش ۱۰، صفحه ۵ و ۶) بخوانید.",
        "en": "Warning for dogs and cats: the calculator gives no numbers for these two species. The cat numbers held "
              "errors (another drug's dose and a dog dose), and for dogs only the label dose was listed, which the book "
              "itself calls 10 to 100 times (or more) greater than needed for most indications; it strongly recommends "
              "lower extra-label doses. Read the doses in the cat section's text (the shared DOGS & CATS part) or in the "
              "book itself (10th edition, pages 5-6).",
    },
    "Lidocaine, Local Anesthetic": {
        "fa": "متن دوز این دارو در برنامه اشتباه است: این متن مربوط به Clonidine است، نه Lidocaine. "
              "از دوزهای این صفحه برای Lidocaine استفاده نکنید و دوز آن را از خود کتاب بخوانید. "
              "رده‌ی دارویی نوشته‌شده هم اشتباه است.",
        "en": "The dosage text of this entry is wrong: it is the text of Clonidine, not Lidocaine. "
              "Do not use the doses on this page for Lidocaine; read them in the book itself. "
              "The drug class shown is wrong too.",
    },
    "Pentobarbital": {
        "fa": "متن دوز این صفحه مربوط به داروهای Euthanasia حاوی Pentobarbital است، نه دوزهای درمانی Pentobarbital. "
              "از آن برای بیهوشی، آرام‌بخشی یا کنترل تشنج استفاده نکنید و دوز را از خود کتاب "
              "(ویرایش ۱۰، حدود صفحه ۹۹۸) بخوانید.",
        "en": "The dosage text on this page belongs to the pentobarbital euthanasia agents, not to therapeutic "
              "Pentobarbital. Do not use it for anesthesia, sedation or seizure control; read the dose in the "
              "book itself (10th edition, about page 998).",
    },
    "Praziquantel/Praziquantel Combination Products": {
        "fa": "متن این صفحه با دوزهای فرآورده‌ی ترکیبی Emodepside/Praziquantel مخلوط است و بعضی عددها مربوط به "
              "Emodepside است، نه Praziquantel (مثلاً 3 mg/kg در گربه). ماشین‌حساب برای این صفحه عددی نمی‌دهد؛ "
              "دوز را از خود کتاب (ویرایش ۱۰، حدود صفحه ۱۰۵۳) بخوانید.",
        "en": "The text on this page is mixed with doses of the Emodepside/Praziquantel combination, and some numbers "
              "are emodepside's, not praziquantel's (for example 3 mg/kg in cats). The calculator gives no numbers "
              "for this page; read the dose in the book itself (10th edition, about page 1053).",
    },
}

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
            "label_en": sp.title(),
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


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
