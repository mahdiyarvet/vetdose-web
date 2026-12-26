"""
Sign-in for VetDose Pro.

Accounts and sessions live in Supabase (project "vetdose-pro"), in a schema the public API
does not expose. The server reaches them only through three database functions
(vd_login, vd_check, vd_logout), so it needs nothing but the publishable key, which is
safe to keep in the code. The user's phone never talks to Supabase, only to our server.

People can also sign up themselves: mobile number (their user name) and a password, proved by
a code sent by SMS (sms.py). Those database functions also want VD_SERVER_KEY, a secret kept only
on the host, so that nobody else can ask for codes. Without it, or without the SMS settings,
sign-up stays closed and the site works as before. Database side: db/signup_and_profiles.sql.

The browser keeps a random session token in an HttpOnly cookie; the database keeps only its hash.
"""

import json
import os
import re
import threading
import time
import urllib.error
import urllib.request

import sms

SUPABASE_URL = os.environ.get("VD_SUPABASE_URL", "https://mawwjvhrsslpvafcvkgc.supabase.co")
SUPABASE_KEY = os.environ.get("VD_SUPABASE_KEY", "sb_publishable_MDOYkp7ijOfxC6HkXHFkkg_RAWZT5UK")

SERVER_KEY = os.environ.get("VD_SERVER_KEY", "").strip()      # a pasted value often ends in a newline

COOKIE = "vd_session"
COOKIE_AGE = 365 * 24 * 3600
CHECK_EVERY = 300          # seconds a good token is trusted before asking the database again


class Unavailable(Exception):
    """The account database could not be reached."""


class Expired(Exception):
    """Right name and password, but the account's access has ended (e.g. the free trial)."""


class Refused(Exception):
    """The database said no; the message is a short code such as not_admin or bad_username."""
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _rpc(name, args):
    req = urllib.request.Request(
        f"{SUPABASE_URL}/rest/v1/rpc/{name}",
        data=json.dumps(args).encode(),
        headers={"apikey": SUPABASE_KEY, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as res:
            body = res.read()
    except urllib.error.HTTPError as e:
        if e.code >= 500:
            raise Unavailable(str(e)) from e
        try:
            code = json.loads(e.read()).get("message") or "refused"
        except (ValueError, AttributeError):
            code = "refused"
        raise Refused(code) from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise Unavailable(str(e)) from e
    return json.loads(body) if body else None


class SupabaseBackend:
    def login(self, username, password, agent):
        return _rpc("vd_login", {"p_username": username, "p_password": password, "p_agent": agent})

    def check(self, token):
        return _rpc("vd_check", {"p_token": token})

    def logout(self, token):
        _rpc("vd_logout", {"p_token": token})

    # Admin: every call carries the admin's own session token; the database checks it
    def admin_list(self, token):
        return _rpc("vd_admin_list", {"p_token": token})

    def admin_save(self, token, username, password, display_name):
        _rpc("vd_admin_save_user", {"p_token": token, "p_username": username,
                                    "p_password": password, "p_display": display_name})

    def admin_set_active(self, token, username, active):
        _rpc("vd_admin_set_active", {"p_token": token, "p_username": username, "p_active": active})

    def admin_end_sessions(self, token, username):
        _rpc("vd_admin_end_sessions", {"p_token": token, "p_username": username})

    def admin_delete(self, token, username):
        _rpc("vd_admin_delete_user", {"p_token": token, "p_username": username})

    # Sign-up and password reset: only our server may ask (p_key)
    def signup_start(self, purpose, phone, password, email, ip):
        return _rpc("vd_signup_start", {"p_key": SERVER_KEY, "p_purpose": purpose, "p_phone": phone,
                                        "p_password": password, "p_email": email, "p_ip": ip})

    def signup_resend(self, ticket, ip):
        return _rpc("vd_signup_resend", {"p_key": SERVER_KEY, "p_ticket": ticket, "p_ip": ip})

    def signup_finish(self, ticket, code, agent):
        return _rpc("vd_signup_finish", {"p_key": SERVER_KEY, "p_ticket": ticket,
                                         "p_code": code, "p_agent": agent})

    # Payments: only our server may ask (p_key)
    def payment_start(self, token, plan, months, rial):
        return _rpc("vd_payment_start", {"p_key": SERVER_KEY, "p_token": token, "p_plan": plan,
                                         "p_months": months, "p_amount": rial})

    def payment_opened(self, number, authority):
        _rpc("vd_payment_opened", {"p_key": SERVER_KEY, "p_id": number, "p_authority": authority})

    def payment_get(self, authority):
        return _rpc("vd_payment_get", {"p_key": SERVER_KEY, "p_authority": authority})

    def payment_unsettled(self, token):
        return _rpc("vd_payment_unsettled", {"p_key": SERVER_KEY, "p_token": token})

    def payment_cancel(self, authority):
        _rpc("vd_payment_cancel", {"p_key": SERVER_KEY, "p_authority": authority})

    def payment_finish(self, authority, ref, card):
        return _rpc("vd_payment_finish", {"p_key": SERVER_KEY, "p_authority": authority,
                                          "p_ref": ref, "p_card": card})

    def admin_payments(self, token):
        return _rpc("vd_admin_payments", {"p_token": token})

    # Profile: the user's own session token
    def profile_get(self, token):
        return _rpc("vd_profile_get", {"p_token": token})

    def profile_save(self, token, full_name, job, education, age, email):
        _rpc("vd_profile_save", {"p_token": token, "p_full_name": full_name, "p_job": job,
                                 "p_education": education, "p_age": age, "p_email": email})

    def change_password(self, token, old, new):
        return _rpc("vd_change_password", {"p_token": token, "p_old": old, "p_new": new})


backend = SupabaseBackend()

# token -> (user, checked_at): spares the database a call on every request
_known = {}
_lock = threading.Lock()


# Persian (۰-۹) and Arabic (٠-٩) digits -> 0-9: a phone on the Persian keyboard types
# "test۱۲۳" for "test123", which then never matches
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def typed(text):
    """What the user meant to type: Latin digits, no stray spaces at the ends."""
    return (text or "").translate(_DIGITS).strip()


_PHONE = re.compile(r"(?:\+98|0098|98|0)?(9[0-9]{9})")


def phone_of(text):
    """09xxxxxxxxx for an Iranian mobile number written any usual way, else None."""
    match = _PHONE.fullmatch(re.sub(r"[\s\-()]", "", typed(text)))
    return "0" + match.group(1) if match else None


def signup_open():
    return bool(SERVER_KEY) and sms.ready()


def send_code(purpose, phone, password, email, ip):
    """Start a sign-up ("signup") or password reset ("reset") and text the code. Returns the ticket."""
    started = backend.signup_start(purpose, phone, password, email, ip)
    sms.send_code(phone, started["code"])
    return started["ticket"]


def resend_code(ticket, ip):
    again = backend.signup_resend(ticket, ip)
    sms.send_code(again["phone"], again["code"])


def confirm_code(ticket, code, agent=""):
    """The session token once the code is right. Raises Refused(wrong_code, expired, ...)."""
    result = backend.signup_finish(ticket, code, (agent or "")[:300])
    if result.get("token"):
        return result["token"]
    raise Refused(result.get("error") or "refused")


def login(username, password, agent=""):
    """A new session token, or None for a wrong name or password (or a locked account).
    Raises Expired when the password is right but the account's access has ended."""
    username, password = phone_of(username) or typed(username), typed(password)
    if not username or not password or len(username) > 60 or len(password) > 200:
        return None
    try:
        token = backend.login(username, password, (agent or "")[:300])
    except Refused:
        return None
    if token == "expired":
        raise Expired()
    return token


def user_for(token, fresh=False):
    """The signed-in user for this token, or None. fresh: ask the database, not the cache."""
    if not token or len(token) > 128:
        return None
    now = time.time()
    with _lock:
        hit = _known.get(token)
    if hit and not fresh and now - hit[1] < CHECK_EVERY:
        return hit[0]
    try:
        user = backend.check(token)
    except Unavailable:
        # the database is out of reach: someone we already know stays in
        return hit[0] if hit else None
    except Refused:
        user = None
    with _lock:
        if user:
            _known[token] = (user, now)
        else:
            _known.pop(token, None)
    return user


def forget(username):
    """Drop cached sessions of this user (disabled, deleted or given a new password)."""
    with _lock:
        for token in [t for t, (user, _) in _known.items() if user.get("username") == username]:
            _known.pop(token, None)


def forget_token(token):
    with _lock:
        _known.pop(token, None)


def logout(token):
    with _lock:
        _known.pop(token, None)
    if token:
        try:
            backend.logout(token)
        except (Unavailable, Refused):
            pass
