"""
Sign-in.  Run with:  python -m unittest

The tests never reach Supabase: a fake account store stands in for it.
"""

import re
import unittest

import auth
from app import app


class FakeBackend:
    """Accounts vet / secret-pass and boss / boss-pass (admin); counts calls so the cache can be checked.
    The admin functions follow the database ones: they check the caller's token themselves."""
    def __init__(self):
        self.users = {}
        self.sessions = {}
        self.checks = 0
        self.down = False
        self.reset()

    def reset(self):
        self.users = {"vet": {"password": "secret-pass", "display_name": "Dr Vet", "is_admin": False, "is_active": True},
                      "boss": {"password": "boss-pass", "display_name": "Boss", "is_admin": True, "is_active": True}}
        self.sessions = {}

    def _user(self, name):
        u = self.users[name]
        return {"username": name, "display_name": u["display_name"], "is_admin": u["is_admin"]}

    def login(self, username, password, agent):
        if self.down:
            raise auth.Unavailable("down")
        u = self.users.get(username.lower())
        if u and u["is_active"] and u["password"] == password:
            if u.get("ended"):
                return "expired"
            token = "tok%d" % (len(self.sessions) + 1 + self.checks)
            self.sessions[token] = username.lower()
            return token
        return None

    def check(self, token):
        self.checks += 1
        if self.down:
            raise auth.Unavailable("down")
        name = self.sessions.get(token)
        return self._user(name) if name and self.users.get(name, {}).get("is_active") else None

    def logout(self, token):
        self.sessions.pop(token, None)

    def _admin(self, token):
        name = self.sessions.get(token)
        if not name or not self.users.get(name, {}).get("is_admin"):
            raise auth.Refused("not_admin")
        return name

    def admin_list(self, token):
        self._admin(token)
        return [dict(self._user(n), is_active=u["is_active"], sessions=list(self.sessions.values()).count(n))
                for n, u in self.users.items()]

    def admin_save(self, token, username, password, display_name):
        self._admin(token)
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,39}", username or ""):
            raise auth.Refused("bad_username")
        if password is not None and len(password) < 8:
            raise auth.Refused("short_password")
        u = self.users.setdefault(username, {"display_name": None, "is_admin": False, "is_active": True})
        u["password"] = password
        u["display_name"] = display_name or u["display_name"]
        self.sessions = {t: n for t, n in self.sessions.items() if n != username or t == token}

    def admin_set_active(self, token, username, active):
        if username == self._admin(token):
            raise auth.Refused("not_yourself")
        if username not in self.users:
            raise auth.Refused("no_user")
        self.users[username]["is_active"] = active

    def admin_end_sessions(self, token, username):
        self._admin(token)
        self.sessions = {t: n for t, n in self.sessions.items() if n != username or t == token}

    def admin_delete(self, token, username):
        if username == self._admin(token):
            raise auth.Refused("not_yourself")
        if not self.users.pop(username, None):
            raise auth.Refused("no_user")


FAKE = FakeBackend()
auth.backend = FAKE


def signed_in_client(username="vet", password="secret-pass"):
    """A test client that has signed in (as the fake vet unless told otherwise)."""
    client = app.test_client()
    response = client.post("/login", data={"username": username, "password": password})
    assert response.status_code == 302, response.status_code
    return client


class AuthTests(unittest.TestCase):
    def setUp(self):
        FAKE.down = False
        FAKE.reset()
        auth._known.clear()
        self.client = app.test_client()

    def test_everything_is_locked_without_signing_in(self):
        response = self.client.get("/?utm_source=instagram")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/login?utm_source=instagram")
        for url in ("/api/drugs", "/api/drug/Xylazine", "/api/exotic/drugs", "/api/exotic/drug/Meloxicam"):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 401, url)
            self.assertEqual(response.get_json(), {"error": "login required"})

    def test_public_files_stay_open(self):
        for url in ("/login", "/health", "/sw.js", "/manifest.json", "/static/style.css",
                    "/static/animals/dog.webp", "/static/fonts.css"):
            with self.client.get(url) as response:
                self.assertEqual(response.status_code, 200, url)

    def test_login_page(self):
        html = self.client.get("/login").get_data(as_text=True)
        for text in ('name="username"', 'name="password"', 'autocomplete="current-password"',
                     'action="/login"', "G-THCLF8LHYS", "ورود به حساب کاربری"):
            self.assertIn(text, html)
        # no external files on the login page either (except the async analytics tag)
        self.assertNotIn('href="http', html)
        self.assertNotIn('src="http', html)

    def test_wrong_password(self):
        response = self.client.post("/login", data={"username": "vet", "password": "nope"})
        self.assertEqual(response.status_code, 401)
        html = response.get_data(as_text=True)
        self.assertIn("نام کاربری یا رمز عبور درست نیست", html)
        self.assertIn('value="vet"', html)          # the name is kept, the password is not
        self.assertNotIn("nope", html)
        self.assertNotIn(auth.COOKIE, response.headers.get("Set-Cookie", ""))
        self.assertEqual(self.client.get("/").status_code, 302)

    def test_persian_digits_and_spaces_are_forgiven(self):
        # phones on the Persian keyboard send ۱۲۳ for 123, and keyboards add a trailing space
        FAKE.users["vet7"] = dict(FAKE.users["vet"], password="test123")
        for name, password in (("vet۷", "test۱۲۳"), (" VET7 ", "test123 "), ("vet٧", "test١٢٣")):
            with self.subTest(name=name):
                auth._known.clear()
                client = app.test_client()
                response = client.post("/login", data={"username": name, "password": password})
                self.assertEqual(response.status_code, 302)
                self.assertEqual(client.get("/").status_code, 200)

    def test_ended_trial(self):
        # right password, but the account's access period is over: say so, give no session
        FAKE.users["vet"]["ended"] = True
        response = self.client.post("/login", data={"username": "vet", "password": "secret-pass"})
        self.assertEqual(response.status_code, 403)
        self.assertIn("دوره‌ی دسترسی این حساب تمام شده است", response.get_data(as_text=True))
        self.assertNotIn(auth.COOKIE, response.headers.get("Set-Cookie", ""))
        self.assertEqual(self.client.get("/").status_code, 302)
        # a wrong password on an ended account still only says "wrong"
        self.assertEqual(self.client.post("/login", data={"username": "vet", "password": "nope"}).status_code, 401)

    def test_empty_and_oversized_input_never_reach_the_database(self):
        for data in ({"username": "", "password": ""}, {"username": "vet", "password": ""},
                     {"username": "x" * 61, "password": "secret-pass"}):
            self.assertEqual(self.client.post("/login", data=data).status_code, 401)

    def test_sign_in_and_out(self):
        response = self.client.post("/login", data={"username": "VET", "password": "secret-pass"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/")
        cookie = response.headers["Set-Cookie"]
        for part in ("vd_session=", "HttpOnly", "SameSite=Lax", "Max-Age=31536000", "Path=/"):
            self.assertIn(part, cookie)
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/api/drug/Xylazine").status_code, 200)
        # the login page sends a signed-in vet straight to the app
        self.assertEqual(self.client.get("/login").headers["Location"], "/")

        response = self.client.post("/logout")
        self.assertEqual(response.headers["Location"], "/login")
        self.assertEqual(self.client.get("/").status_code, 302)
        self.assertEqual(self.client.get("/api/drugs").status_code, 401)

    def test_cookie_is_secure_behind_https(self):
        response = self.client.post("/login", data={"username": "vet", "password": "secret-pass"},
                                    headers={"X-Forwarded-Proto": "https"})
        self.assertIn("Secure", response.headers["Set-Cookie"])

    def test_a_forged_token_is_refused(self):
        self.client.set_cookie(auth.COOKIE, "made-up-token")
        self.assertEqual(self.client.get("/").status_code, 302)
        self.client.set_cookie(auth.COOKIE, "x" * 500)
        self.assertEqual(self.client.get("/api/drugs").status_code, 401)

    def test_good_tokens_are_not_checked_on_every_request(self):
        client = signed_in_client()
        before = FAKE.checks
        for _ in range(5):
            client.get("/api/drugs")
        self.assertLessEqual(FAKE.checks - before, 1)

    def test_database_out_of_reach(self):
        client = signed_in_client()
        client.get("/")                     # known to this server now
        FAKE.down = True
        auth._known.update({k: (v[0], 0) for k, v in auth._known.items()})   # cache too old
        self.assertEqual(client.get("/api/drugs").status_code, 200)        # a known vet stays in
        response = self.client.post("/login", data={"username": "vet", "password": "secret-pass"})
        self.assertEqual(response.status_code, 503)
        self.assertIn("سرور ورود در دسترس نیست", response.get_data(as_text=True))
        self.assertEqual(self.client.get("/").status_code, 302)            # a stranger does not

    def test_pages_are_not_kept_by_shared_caches(self):
        client = signed_in_client()
        self.assertIn("private", client.get("/").headers["Cache-Control"])
        self.assertIn("private", client.get("/api/drugs").headers["Cache-Control"])

    def test_app_has_a_sign_out_button(self):
        html = signed_in_client().get("/").get_data(as_text=True)
        self.assertIn('action="/logout"', html)


class AdminTests(unittest.TestCase):
    def setUp(self):
        FAKE.down = False
        FAKE.reset()
        auth._known.clear()
        self.boss = signed_in_client("boss", "boss-pass")

    def post(self, client, url, body=None):
        return client.post(url, json=body or {})

    def test_admin_page_only_for_admins(self):
        self.assertEqual(self.boss.get("/admin").status_code, 200)
        vet = signed_in_client()
        self.assertEqual(vet.get("/admin").headers["Location"], "/")
        self.assertEqual(app.test_client().get("/admin").status_code, 302)
        self.assertEqual(vet.get("/api/admin/users").status_code, 403)
        self.assertEqual(self.post(vet, "/api/admin/users", {"username": "x-new", "password": "long-enough"}).status_code, 403)
        self.assertEqual(self.post(vet, "/api/admin/users/boss/disable").status_code, 403)
        self.assertEqual(app.test_client().get("/api/admin/users").status_code, 401)

    def test_admin_link_only_in_an_admins_app(self):
        self.assertIn('href="/admin"', self.boss.get("/").get_data(as_text=True))
        self.assertNotIn('href="/admin"', signed_in_client().get("/").get_data(as_text=True))

    def test_list_users(self):
        names = {u["username"] for u in self.boss.get("/api/admin/users").get_json()}
        self.assertEqual(names, {"vet", "boss"})

    def test_add_user_who_can_then_sign_in(self):
        r = self.post(self.boss, "/api/admin/users", {"username": " Dr.Ahmadi ", "password": "abcd-2345-XYZW", "display_name": "دکتر احمدی"})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(FAKE.users["dr.ahmadi"]["display_name"], "دکتر احمدی")
        self.assertEqual(signed_in_client("dr.ahmadi", "abcd-2345-XYZW").get("/").status_code, 200)

    def test_bad_input_is_refused(self):
        self.assertEqual(self.post(self.boss, "/api/admin/users", {"username": "a b", "password": "long-enough"}).get_json(),
                         {"error": "bad_username"})
        self.assertEqual(self.post(self.boss, "/api/admin/users", {"username": "newvet", "password": "short"}).get_json(),
                         {"error": "short_password"})

    def test_form_posts_are_refused(self):
        # another site can send a form but not JSON: only JSON is accepted
        r = self.boss.post("/api/admin/users", data={"username": "x-new", "password": "long-enough"})
        self.assertEqual(r.status_code, 415)
        self.assertNotIn("x-new", FAKE.users)

    def test_new_password_signs_the_user_out(self):
        vet = signed_in_client()
        self.assertEqual(vet.get("/api/drugs").status_code, 200)
        self.post(self.boss, "/api/admin/users", {"username": "vet", "password": "a-new-password"})
        self.assertEqual(vet.get("/api/drugs").status_code, 401)
        self.assertEqual(signed_in_client("vet", "a-new-password").get("/").status_code, 200)

    def test_disable_enable_and_end_sessions(self):
        vet = signed_in_client()
        self.assertEqual(self.post(self.boss, "/api/admin/users/vet/disable").status_code, 200)
        self.assertEqual(vet.get("/api/drugs").status_code, 401)
        r = app.test_client().post("/login", data={"username": "vet", "password": "secret-pass"})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(self.post(self.boss, "/api/admin/users/vet/enable").status_code, 200)
        vet = signed_in_client()
        self.assertEqual(self.post(self.boss, "/api/admin/users/vet/end-sessions").status_code, 200)
        self.assertEqual(vet.get("/api/drugs").status_code, 401)

    def test_delete_user(self):
        self.assertEqual(self.post(self.boss, "/api/admin/users/vet/delete").status_code, 200)
        self.assertNotIn("vet", FAKE.users)
        self.assertEqual(self.post(self.boss, "/api/admin/users/vet/delete").status_code, 404)

    def test_admin_cannot_lock_themself_out(self):
        for action in ("disable", "delete"):
            self.assertEqual(self.post(self.boss, f"/api/admin/users/boss/{action}").get_json(), {"error": "not_yourself"})
        self.assertEqual(self.boss.get("/admin").status_code, 200)

    def test_unknown_action(self):
        self.assertEqual(self.post(self.boss, "/api/admin/users/vet/explode").status_code, 404)


if __name__ == "__main__":
    unittest.main()
