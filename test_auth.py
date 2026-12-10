"""
Sign-in.  Run with:  python -m unittest

The tests never reach Supabase: a fake account store stands in for it.
"""

import unittest

import auth
from app import app


class FakeBackend:
    """One account (vet / secret-pass); counts calls so the token cache can be checked."""
    def __init__(self):
        self.sessions = {}
        self.checks = 0
        self.down = False

    def login(self, username, password, agent):
        if self.down:
            raise auth.Unavailable("down")
        if username.lower() == "vet" and password == "secret-pass":
            token = "tok%d" % (len(self.sessions) + 1)
            self.sessions[token] = {"username": "vet", "display_name": "Dr Vet"}
            return token
        return None

    def check(self, token):
        self.checks += 1
        if self.down:
            raise auth.Unavailable("down")
        return self.sessions.get(token)

    def logout(self, token):
        self.sessions.pop(token, None)


FAKE = FakeBackend()
auth.backend = FAKE


def signed_in_client():
    """A test client that has signed in as the fake vet."""
    client = app.test_client()
    response = client.post("/login", data={"username": "vet", "password": "secret-pass"})
    assert response.status_code == 302, response.status_code
    return client


class AuthTests(unittest.TestCase):
    def setUp(self):
        FAKE.down = False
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


if __name__ == "__main__":
    unittest.main()
