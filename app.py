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
from flask import Flask, render_template, jsonify, request, redirect, g

import account
import auth
import payment

from default_doses import load_default_doses
from exotic import Reference

# Windows Python may not know .webp (the animal photos); serve them as images everywhere
mimetypes.add_type("image/webp", ".webp")

app = Flask(__name__)
app.register_blueprint(account.pages)
app.register_blueprint(payment.pages)
app.context_processor(lambda: {"signup_open": auth.signup_open(), "pay_open": payment.ready(),
                               "plans": payment.for_sale(), "toman": payment.toman})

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


SITE = "https://vetdosepro.ir"


@app.route("/robots.txt")
def robots():
    """For search engines: only the pages that open without an account are worth crawling"""
    text = f"User-agent: *\nDisallow: /api/\nDisallow: /admin\n\nSitemap: {SITE}/sitemap.xml\n"
    return app.response_class(text, mimetype="text/plain")


@app.route("/sitemap.xml")
def sitemap():
    """The public pages, for Google"""
    urls = "".join(f"<url><loc>{SITE}{path}</loc></url>" for path in ("/dose-calculator", "/pricing", "/terms"))
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n')
    return app.response_class(xml, mimetype="application/xml")


# ---------------------------------------------------------------------------
# Sign-in: everything but the login page, static files and the keep-alive needs an account
# ---------------------------------------------------------------------------
PUBLIC = ("/login", "/terms", "/dose-calculator", "/health", "/sw.js", "/manifest.json", "/robots.txt", "/sitemap.xml") + account.PUBLIC + payment.PUBLIC


@app.before_request
def require_login():
    if request.path in PUBLIC or request.path.startswith("/static/"):
        return None
    token = request.cookies.get(auth.COOKIE)
    g.user = auth.user_for(token)
    if g.user:
        # someone who just signed up fills in their profile first (asked again without the
        # cache: it may have been filled in, or the account paid for, a moment ago)
        if request.path == "/" and (g.user.get("needs_profile") or g.user.get("awaiting_payment")):
            g.user = auth.user_for(token, fresh=True) or g.user
            if g.user.get("needs_profile"):
                return redirect("/profile")
        # signed up but not paid yet: the account's own pages and nothing else
        if g.user.get("awaiting_payment") and request.path not in account.BEFORE_PAYMENT:
            if request.path.startswith("/api/"):
                return jsonify({"error": "awaiting payment"}), 403
            return redirect("/waiting")
        return None
    if request.path.startswith("/api/"):
        return jsonify({"error": "login required"}), 401
    # keep the query string (campaign tags) for the analytics on the login page
    query = request.query_string.decode()
    return redirect("/login" + ("?" + query if query else ""))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        if auth.user_for(request.cookies.get(auth.COOKIE)):
            return redirect("/")
        return render_template("login.html", error=None, username="")
    username = (request.form.get("username") or "").strip()
    password = request.form.get("password") or ""
    try:
        token = auth.login(username, password, request.headers.get("User-Agent", ""))
    except auth.Unavailable:
        return render_template("login.html", error="unavailable", username=username), 503
    except auth.Expired:
        return render_template("login.html", error="expired", username=username), 403
    if not token:
        return render_template("login.html", error="wrong", username=username), 401
    return account.sign_in(redirect("/"), token)


@app.route("/terms")
def terms():
    """Terms of use and ownership notice: public, so it can be read before signing in"""
    return render_template("terms.html")


@app.route("/dose-calculator")
def intro():
    """What the calculator is, for people who come from a search. Public: no drug or dose is shown"""
    return render_template("intro.html", site=SITE)


@app.route("/logout", methods=["POST"])
def logout():
    auth.logout(request.cookies.get(auth.COOKIE))
    response = redirect("/login")
    response.delete_cookie(auth.COOKIE, path="/")
    return response


# ---------------------------------------------------------------------------
# Admin: the vet issues, resets, disables and deletes accounts
# ---------------------------------------------------------------------------
ADMIN_ERRORS = {"not_admin": 403, "no_user": 404}


def _is_admin():
    return bool(getattr(g, "user", None) and g.user.get("is_admin"))


def _admin_call(action, *args):
    """Run an admin action; the database checks the admin's own token again."""
    if not _is_admin():
        return jsonify({"error": "not_admin"}), 403
    # a JSON body cannot be sent by another site's form: no cross-site requests
    if request.method == "POST" and not request.is_json:
        return jsonify({"error": "json_required"}), 415
    token = request.cookies.get(auth.COOKIE)
    try:
        result = getattr(auth.backend, action)(token, *args)
    except auth.Refused as e:
        return jsonify({"error": e.code}), ADMIN_ERRORS.get(e.code, 400)
    except auth.Unavailable:
        return jsonify({"error": "unavailable"}), 503
    return jsonify(result if result is not None else {"ok": True})


@app.route("/admin")
def admin_page():
    if not _is_admin():
        return redirect("/")
    return render_template("admin.html", me=g.user)


@app.route("/api/admin/users", methods=["GET", "POST"])
def admin_users():
    if request.method == "GET":
        return _admin_call("admin_list")
    data = request.get_json(silent=True) or {}
    username = str(data.get("username") or "").strip().lower()
    password = data.get("password") or None
    display = (str(data.get("display_name") or "").strip() or None)
    response = _admin_call("admin_save", username, password, display)
    if password:
        auth.forget(username)
    return response


@app.route("/api/admin/payments")
def admin_payments():
    return _admin_call("admin_payments")


@app.route("/api/admin/users/<username>/<action>", methods=["POST"])
def admin_user_action(username, action):
    username = username.lower()
    if action in ("enable", "disable"):
        response = _admin_call("admin_set_active", username, action == "enable")
    elif action == "end-sessions":
        response = _admin_call("admin_end_sessions", username)
    elif action == "delete":
        response = _admin_call("admin_delete", username)
    else:
        return jsonify({"error": "unknown"}), 404
    if action != "enable":
        auth.forget(username)
    return response


@app.after_request
def no_store_pages(response):
    # a signed-in page must never be kept by a shared cache (Cloudflare) and shown to someone else
    if not request.path.startswith("/static/"):
        response.headers.setdefault("Cache-Control", "private, no-cache")
    elif response.status_code in (200, 304):
        # Styles, scripts, fonts and photos are the same for everyone. Their addresses carry a
        # version (?v=N, bumped on every change), so the phone and Cloudflare may keep them:
        # otherwise every visit fetches them again from the host in America.
        response.headers["Cache-Control"] = ("public, max-age=31536000, immutable" if request.query_string
                                             else "public, max-age=86400")
    return response


@app.route("/")
def index():
    return render_template("index.html", is_admin=_is_admin(), has_profile=account.has_profile(g.user))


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
