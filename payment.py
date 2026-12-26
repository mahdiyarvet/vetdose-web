"""
Buying a subscription through ZarinPal: price list, pre-invoice, payment and the way back.

Set on the host (Render):
    ZARINPAL_MERCHANT_ID   the 36-character code of the gateway. A secret of the vet's account.
    ZARINPAL_URL           the address of tools/pay_relay on the host in Iran, which passes the calls on.
                           The gateway only takes calls from registered server addresses.
    ZARINPAL_RELAY_KEY     the key that relay asks for
On a developer's computer ZARINPAL_SANDBOX=1 uses ZarinPal's test gateway, where no money moves.
Until the prices, the server key and the merchant ID are all there, the pages show but the pay
button is off. Database side: db/payments.sql.
"""

import json
import logging
import os
import re
import urllib.error
import urllib.request

from flask import Blueprint, g, redirect, render_template, request

import auth

pages = Blueprint("payment", __name__)
log = logging.getLogger(__name__)

PUBLIC = ("/pricing", "/pay/callback")

# price in toman; None = not decided yet, and then nothing is for sale
PLANS = {
    "m1": {"months": 1, "toman": 190_000, "fa": "۱ ماهه", "en": "1 month"},
    "m6": {"months": 6, "toman": 890_000, "fa": "۶ ماهه", "en": "6 months"},
    "m12": {"months": 12, "toman": 1_490_000, "fa": "۱ ساله", "en": "1 year"},
}

SITE = "https://vetdosepro.ir"      # ZarinPal only sends people back to the registered domain
LIVE = "https://payment.zarinpal.com"
TEST = "https://sandbox.zarinpal.com"
TEST_MERCHANT = "00000000-0000-0000-0000-000000000000"
AUTHORITY = re.compile(r"[A-Za-z0-9]{10,64}")


class NotAnswered(Exception):
    """ZarinPal could not be reached, or did not make sense."""


def sandbox():
    # pretend money must never open a real account: not on Render, whatever its settings
    return os.environ.get("ZARINPAL_SANDBOX") == "1" and not os.environ.get("RENDER")


def merchant():
    return TEST_MERCHANT if sandbox() else os.environ.get("ZARINPAL_MERCHANT_ID", "").strip()


def for_sale():
    return {key: plan for key, plan in PLANS.items() if plan["toman"]}


def ready():
    """Can people pay now?"""
    return bool(for_sale() and auth.SERVER_KEY and len(merchant()) == 36)


def toman(amount, persian=True):
    text = f"{amount:,}"
    return text.translate(str.maketrans("0123456789,", "۰۱۲۳۴۵۶۷۸۹٬")) if persian else text


# ---------------------------------------------------------------------------
# ZarinPal
# ---------------------------------------------------------------------------
def _call(name, body):
    """(data, error code) of ZarinPal's answer; exactly one of them is set."""
    base = TEST if sandbox() else (os.environ.get("ZARINPAL_URL") or LIVE).rstrip("/")
    req = urllib.request.Request(f"{base}/pg/v4/payment/{name}.json",
                                 data=json.dumps(dict(body, merchant_id=merchant())).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Accept": "application/json",
                                          "X-Relay-Key": "" if sandbox() else os.environ.get("ZARINPAL_RELAY_KEY", "")})
    try:
        try:
            with urllib.request.urlopen(req, timeout=10) as response:
                answer = json.loads(response.read())
        except urllib.error.HTTPError as e:      # a refusal comes with a reason
            answer = json.loads(e.read())
        data, errors = answer.get("data"), answer.get("errors")
        if isinstance(data, dict) and data.get("code") in (100, 101):
            return data, None
        return None, int(errors["code"])
    except (OSError, ValueError, AttributeError, KeyError, TypeError) as e:
        log.warning("ZarinPal %s: %s", name, type(e).__name__)
        raise NotAnswered() from None


def _settle(payment):
    """Ask ZarinPal whether this payment was made; if so, give the subscription. The payment as it now is."""
    if payment["status"] == "paid":
        return payment
    data, error = _call("verify", {"amount": payment["amount_rial"], "authority": payment["authority"]})
    if error:
        log.info("Payment not made: %s", error)
        return payment
    # 101: already verified, but our own note of it was lost; the database gives the months only once
    paid = auth.backend.payment_finish(payment["authority"], str(data.get("ref_id") or ""), data.get("card_pan"))
    auth.forget(paid["username"])
    return paid


def settle_lost(token):
    """Payments of this user whose way back was cut (closed browser, lost signal). True if one was paid."""
    found = False
    if ready():
        try:
            for payment in auth.backend.payment_unsettled(token):
                found = _settle(payment)["status"] == "paid" or found
        except (NotAnswered, auth.Refused, auth.Unavailable):
            pass
    return found


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------
@pages.route("/pricing")
def pricing():
    user = auth.user_for(request.cookies.get(auth.COOKIE))
    return render_template("pricing.html", signed_in=bool(user), can_buy=not user or _can_buy(user))


def _can_buy(user):
    """Only accounts made by signing up buy; the admin's own accounts have nothing to pay."""
    return auth.phone_of(user["username"]) == user["username"] and not user.get("is_admin")


def _invoice(key, error=None, status=200):
    token = request.cookies.get(auth.COOKIE)
    try:
        data = auth.backend.profile_get(token)
    except auth.Refused:
        return redirect("/login")
    except auth.Unavailable:
        data, error, status = {}, "unavailable", 503
    left = data.get("access_until") if not g.user.get("access_ended") else None
    return render_template("buy.html", key=key, plan=PLANS[key], left=left, phone=g.user["username"],
                           name=(data.get("profile") or {}).get("full_name"), error=error), status


@pages.route("/buy", methods=["GET", "POST"])
def buy():
    if not _can_buy(g.user):
        return redirect("/")
    key = request.values.get("plan", "")
    if key not in for_sale():
        return redirect("/pricing")
    token = request.cookies.get(auth.COOKIE)
    if request.method == "GET":
        if settle_lost(token):
            return redirect("/profile?bought=1")
        return _invoice(key)
    if not ready():
        return _invoice(key, "pay_closed", 503)

    plan = PLANS[key]
    rial = plan["toman"] * 10
    try:
        number = auth.backend.payment_start(token, key, plan["months"], rial)
        data, error = _call("request", {
            "amount": rial, "currency": "IRR", "description": f"اشتراک {plan['fa']} VetDose Pro",
            "callback_url": (request.url_root.rstrip("/") if sandbox() else SITE) + "/pay/callback",
            "metadata": {"mobile": g.user["username"], "order_id": str(number)}})
        if error or not AUTHORITY.fullmatch(str(data.get("authority"))):
            log.warning("ZarinPal did not open the payment: %s", error)
            return _invoice(key, "pay_failed", 502)
        auth.backend.payment_opened(number, data["authority"])
    except auth.Refused as e:
        if e.code == "no_session":
            return redirect("/login")
        return _invoice(key, "pay_too_many" if e.code == "too_many" else "pay_refused", 400)
    except (NotAnswered, auth.Unavailable):
        return _invoice(key, "pay_failed", 502)
    return redirect(f"{TEST if sandbox() else LIVE}/pg/StartPay/{data['authority']}")


@pages.route("/pay/callback")
def callback():
    """ZarinPal sends the buyer back here. Nothing in the address is believed: ZarinPal is asked again."""
    authority = request.args.get("Authority", "")
    if not AUTHORITY.fullmatch(authority):
        return redirect("/pricing")
    try:
        payment = auth.backend.payment_get(authority)
        if not payment:
            return redirect("/pricing")
        if request.args.get("Status") == "OK":
            payment = _settle(payment)
        elif payment["status"] == "open":
            auth.backend.payment_cancel(authority)
    except (NotAnswered, auth.Refused, auth.Unavailable):
        return render_template("paid.html", state="unknown", again=request.full_path), 503
    if payment["status"] == "paid":
        return render_template("paid.html", state="paid", payment=payment, plan=PLANS.get(payment["plan"]))
    return render_template("paid.html", state="failed", payment=payment)
