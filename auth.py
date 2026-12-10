"""
Sign-in for VetDose Pro.

Accounts and sessions live in Supabase (project "vetdose-pro"), in a schema the public API
does not expose. The server reaches them only through three database functions
(vd_login, vd_check, vd_logout), so it needs nothing but the publishable key, which is
safe to keep in the code. The user's phone never talks to Supabase, only to our server.

The browser keeps a random session token in an HttpOnly cookie; the database keeps only its hash.
"""

import json
import os
import threading
import time
import urllib.error
import urllib.request

SUPABASE_URL = os.environ.get("VD_SUPABASE_URL", "https://mawwjvhrsslpvafcvkgc.supabase.co")
SUPABASE_KEY = os.environ.get("VD_SUPABASE_KEY", "sb_publishable_MDOYkp7ijOfxC6HkXHFkkg_RAWZT5UK")

COOKIE = "vd_session"
COOKIE_AGE = 365 * 24 * 3600
CHECK_EVERY = 300          # seconds a good token is trusted before asking the database again


class Unavailable(Exception):
    """The account database could not be reached."""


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


backend = SupabaseBackend()

# token -> (user, checked_at): spares the database a call on every request
_known = {}
_lock = threading.Lock()


def login(username, password, agent=""):
    """A new session token, or None for a wrong name or password (or a locked account)."""
    if not username or not password or len(username) > 60 or len(password) > 200:
        return None
    return backend.login(username, password, (agent or "")[:300])


def user_for(token):
    """The signed-in user for this token, or None."""
    if not token or len(token) > 128:
        return None
    now = time.time()
    with _lock:
        hit = _known.get(token)
    if hit and now - hit[1] < CHECK_EVERY:
        return hit[0]
    try:
        user = backend.check(token)
    except Unavailable:
        # the database is out of reach: someone we already know stays in
        return hit[0] if hit else None
    with _lock:
        if user:
            _known[token] = (user, now)
        else:
            _known.pop(token, None)
    return user


def logout(token):
    with _lock:
        _known.pop(token, None)
    if token:
        try:
            backend.logout(token)
        except Unavailable:
            pass
