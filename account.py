"""
Sign-up with an SMS code, forgotten password, and the user's profile.
The user name of someone who signs up is their mobile number (09xxxxxxxxx).
"""

import re
import time

from flask import Blueprint, g, redirect, render_template, request

import auth
import payment
import sms

pages = Blueprint("account", __name__)

# pages that work without signing in
PUBLIC = ("/register", "/forgot", "/verify", "/verify/resend")

# all that someone who signed up can open until they have paid
BEFORE_PAYMENT = ("/waiting", "/buy", "/profile", "/profile/password", "/logout")

PENDING = "vd_code"          # cookie of a sign-up waiting for its code: purpose.phone.sent-at.ticket
PENDING_AGE = 30 * 60
RESEND_WAIT = 90             # seconds; the database enforces the same
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
MIN_PASSWORD = 6
EDUCATION = (("diploma", "دیپلم", "High school diploma"),
             ("associate", "کاردانی", "Associate degree"),
             ("bachelor", "کارشناسی", "Bachelor's degree"),
             ("master", "کارشناسی ارشد", "Master's degree"),
             ("dvm_student", "دانشجوی دامپزشکی", "Veterinary student"),
             ("dvm", "دکترای حرفه‌ای دامپزشکی (DVM)", "Veterinary doctor (DVM)"),
             ("specialist", "دکترای تخصصی (DVSc / PhD)", "Specialist / PhD"),
             ("other", "سایر", "Other"))


def secure():
    return request.is_secure or request.headers.get("X-Forwarded-Proto", "") == "https"


def sign_in(response, token):
    response.set_cookie(auth.COOKIE, token, max_age=auth.COOKIE_AGE, httponly=True,
                        secure=secure(), samesite="Lax", path="/")
    return response


def _ip():
    """The visitor's address, for the SMS limits (the CDN and the host sit in front)."""
    forwarded = request.headers.get("ar-real-ip") or request.headers.get("X-Forwarded-For", "")
    return (forwarded.split(",")[0].strip() or request.remote_addr or "")[:60]


def _signed_in():
    return auth.user_for(request.cookies.get(auth.COOKIE))


def _pending():
    """(purpose, phone, sent_at, ticket) of the sign-up this browser is in the middle of, or None."""
    parts = request.cookies.get(PENDING, "").split(".")
    if len(parts) != 4 or parts[0] not in ("signup", "reset") or auth.phone_of(parts[1]) != parts[1] \
            or not parts[2].isdigit():
        return None
    return parts[0], parts[1], int(parts[2]), parts[3]


def _keep(response, purpose, phone, ticket):
    response.set_cookie(PENDING, f"{purpose}.{phone}.{int(time.time())}.{ticket}", max_age=PENDING_AGE,
                        httponly=True, secure=secure(), samesite="Lax", path="/")
    return response


# ---------------------------------------------------------------------------
# Step 1: number and password
# ---------------------------------------------------------------------------
def _start(purpose, template):
    if _signed_in():
        return redirect("/")
    if not auth.signup_open():
        return redirect("/login")
    if request.method == "GET":
        return render_template(template, error=None, phone="", email="")

    typed_phone = (request.form.get("phone") or "").strip()[:30]
    email = (request.form.get("email") or "").strip()[:120]
    password = auth.typed(request.form.get("password"))
    phone = auth.phone_of(typed_phone)

    def again(error, status):
        return render_template(template, error=error, phone=typed_phone, email=email), status

    if not phone:
        return again("bad_phone", 400)
    if not MIN_PASSWORD <= len(password) <= 200:
        return again("short_password", 400)
    if email and not EMAIL.fullmatch(email):
        return again("bad_email", 400)
    try:
        ticket = auth.send_code(purpose, phone, password, email or None, _ip())
    except auth.Refused as e:
        return again(e.code, 429 if e.code in ("too_soon", "too_many", "daily_cap") else 400)
    except auth.Unavailable:
        return again("unavailable", 503)
    except sms.NotSent:
        return again("sms", 502)
    return _keep(redirect("/verify"), purpose, phone, ticket)


@pages.route("/register", methods=["GET", "POST"])
def register():
    return _start("signup", "register.html")


@pages.route("/forgot", methods=["GET", "POST"])
def forgot():
    return _start("reset", "forgot.html")


# ---------------------------------------------------------------------------
# Step 2: the code from the SMS
# ---------------------------------------------------------------------------
def _verify_page(pending, error=None, sent=False, status=200):
    purpose, phone, sent_at, _ = pending
    hidden = phone[:4] + "***" + phone[-4:]
    wait = max(0, min(RESEND_WAIT, sent_at + RESEND_WAIT - int(time.time())))
    return render_template("verify.html", purpose=purpose, phone=hidden, error=error,
                           sent=sent, wait=wait), status


@pages.route("/verify", methods=["GET", "POST"])
def verify():
    pending = _pending()
    if not pending:
        return redirect("/register")
    purpose, ticket = pending[0], pending[3]
    if request.method == "GET":
        return _verify_page(pending, sent=request.args.get("sent") == "1")

    code = auth.typed(request.form.get("code"))
    if not re.fullmatch(r"[0-9]{5}", code):
        return _verify_page(pending, "wrong_code", status=400)
    try:
        token = auth.confirm_code(ticket, code, request.headers.get("User-Agent", ""))
    except auth.Refused as e:
        return _verify_page(pending, e.code, status=400)
    except auth.Unavailable:
        return _verify_page(pending, "unavailable", status=503)
    response = redirect("/profile?welcome=1" if purpose == "signup" else "/")
    response.delete_cookie(PENDING, path="/")
    return sign_in(response, token)


@pages.route("/verify/resend", methods=["POST"])
def resend():
    pending = _pending()
    if not pending:
        return redirect("/register")
    purpose, phone, _, ticket = pending
    try:
        auth.resend_code(ticket, _ip())
    except auth.Refused as e:
        return _verify_page(pending, e.code, status=429)
    except auth.Unavailable:
        return _verify_page(pending, "unavailable", status=503)
    except sms.NotSent:
        return _verify_page(pending, "sms", status=502)
    return _keep(redirect("/verify?sent=1"), purpose, phone, ticket)


# ---------------------------------------------------------------------------
# Profile (signed in; only accounts made by signing up)
# ---------------------------------------------------------------------------
def has_profile(user):
    name = (user or {}).get("username") or ""
    return auth.phone_of(name) == name and bool(name)


@pages.route("/waiting")
def waiting():
    # not from the cache, so that a payment opens the app at once
    token = request.cookies.get(auth.COOKIE)
    user = auth.user_for(token, fresh=True) or g.user
    if user.get("awaiting_payment") and payment.settle_lost(token):
        user = auth.user_for(token, fresh=True) or g.user
    if not user.get("awaiting_payment"):
        return redirect("/")
    if user.get("needs_profile"):
        return redirect("/profile")
    return render_template("waiting.html", phone=user["username"], ended=user.get("access_ended"))


def _profile_page(form=None, error=None, status=200, **flags):
    token = request.cookies.get(auth.COOKIE)
    try:
        data = auth.backend.profile_get(token)
    except auth.Refused:
        return redirect("/login")
    except auth.Unavailable:
        return render_template("profile.html", data=None, form={}, error="unavailable",
                               education=EDUCATION, welcome=False), 503
    saved = data.get("profile") or {}
    if form is None:
        form = dict(saved, email=data.get("email") or "")
    flags.setdefault("welcome", not saved)
    return render_template("profile.html", data=data, form=form, error=error,
                           education=EDUCATION, **flags), status


@pages.route("/profile", methods=["GET", "POST"])
def profile():
    if not has_profile(g.user):
        return redirect("/")
    if request.method == "GET":
        return _profile_page(done=request.args.get("saved") == "1",
                             password_done=request.args.get("password") == "1",
                             bought=request.args.get("bought") == "1")

    form = {key: " ".join((request.form.get(key) or "").split())[:120]
            for key in ("full_name", "job", "education", "age", "email")}
    age = auth.typed(form["age"])
    if not 3 <= len(form["full_name"]) <= 80:
        return _profile_page(form, "full_name", 400)
    if not 2 <= len(form["job"]) <= 80:
        return _profile_page(form, "job", 400)
    if form["education"] not in [key for key, _, _ in EDUCATION]:
        return _profile_page(form, "education", 400)
    if not (re.fullmatch(r"[0-9]{1,3}", age) and 12 <= int(age) <= 100):
        return _profile_page(form, "age", 400)
    if form["email"] and not EMAIL.fullmatch(form["email"]):
        return _profile_page(form, "bad_email", 400)

    token = request.cookies.get(auth.COOKIE)
    first_time = bool(g.user.get("needs_profile"))
    try:
        auth.backend.profile_save(token, form["full_name"], form["job"], form["education"],
                                  int(age), form["email"] or None)
    except auth.Refused as e:
        return redirect("/login") if e.code == "no_session" else _profile_page(form, "unavailable", 400)
    except auth.Unavailable:
        return _profile_page(form, "unavailable", 503)
    auth.forget_token(token)
    return redirect("/" if first_time else "/profile?saved=1")


@pages.route("/profile/password", methods=["POST"])
def password():
    if not has_profile(g.user):
        return redirect("/")
    old = auth.typed(request.form.get("old"))
    new = auth.typed(request.form.get("new"))
    try:
        answer = auth.backend.change_password(request.cookies.get(auth.COOKIE), old, new)
    except auth.Refused:
        return redirect("/login")
    except auth.Unavailable:
        return _profile_page(error="unavailable", status=503)
    if answer != "ok":
        return _profile_page(error="password_" + str(answer), status=400)
    return redirect("/profile?password=1")
