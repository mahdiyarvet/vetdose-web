"""
Sign-up with an SMS code, forgotten password and profile.  Run with:  python -m unittest

No SMS is sent and Supabase is never reached: fakes stand in for both.
"""

import io
import json
import os
import unittest
from unittest import mock

import account
import auth
import sms
from app import PUBLIC, app
from test_auth import FakeBackend, signed_in_client

PHONE = "09123456789"
SETTINGS = {"MELIPAYAMAK_TOKEN": "secret-token", "MELIPAYAMAK_BODY_ID": ""}


class PhoneBackend(FakeBackend):
    """FakeBackend plus the sign-up and profile functions of the database."""
    def reset(self):
        super().reset()
        self.pending = {}
        self.profiles = {}
        self.ips = []
        self.refuse = None
        self.code = 12345

    def _user(self, name):
        user = super()._user(name)
        user["needs_profile"] = auth.phone_of(name) == name and name not in self.profiles
        user["awaiting_payment"] = self.users[name].get("awaiting_payment", False)
        return user

    def _new_code(self):
        self.code += 1
        return "%05d" % self.code

    def signup_start(self, purpose, phone, password, email, ip):
        if self.refuse:
            raise auth.Refused(self.refuse)
        if purpose == "signup" and phone in self.users:
            raise auth.Refused("exists")
        if purpose == "reset" and phone not in self.users:
            raise auth.Refused("no_user")
        self.ips.append(ip)
        ticket = "t%d" % (len(self.pending) + 1)
        self.pending[ticket] = {"purpose": purpose, "phone": phone, "password": password,
                                "email": email, "code": self._new_code()}
        return {"ticket": ticket, "code": self.pending[ticket]["code"]}

    def signup_resend(self, ticket, ip):
        if self.refuse:
            raise auth.Refused(self.refuse)
        p = self.pending[ticket]
        p["code"] = self._new_code()
        return {"phone": p["phone"], "code": p["code"]}

    def signup_finish(self, ticket, code, agent):
        p = self.pending.get(ticket)
        if not p:
            return {"error": "expired"}
        if code != p["code"]:
            return {"error": "wrong_code"}
        del self.pending[ticket]
        name = p["phone"]
        if p["purpose"] == "signup":
            self.users[name] = {"password": p["password"], "display_name": None, "is_admin": False,
                                "is_active": True, "email": p["email"], "awaiting_payment": True}
        else:
            self.users[name]["password"] = p["password"]
            self.sessions = {t: n for t, n in self.sessions.items() if n != name}
        return {"token": self.login(name, p["password"], agent)}

    def profile_get(self, token):
        name = self.sessions[token]
        return {"username": name, "email": self.users[name].get("email"),
                "access_until": self.users[name].get("access_until"), "profile": self.profiles.get(name)}

    def profile_save(self, token, full_name, job, education, age, email):
        name = self.sessions[token]
        self.profiles[name] = {"full_name": full_name, "job": job, "education": education, "age": age}
        self.users[name]["email"] = email

    def change_password(self, token, old, new):
        name = self.sessions[token]
        if self.users[name]["password"] != old:
            return "wrong"
        if len(new) < 6:
            return "short"
        self.users[name]["password"] = new
        return "ok"


class Base(unittest.TestCase):
    open = True

    def setUp(self):
        self.fake = PhoneBackend()
        self.texts = []          # (phone, code) "sent"
        patches = [mock.patch.object(auth, "backend", self.fake),
                   mock.patch.object(auth, "SERVER_KEY", "server-key" if self.open else ""),
                   mock.patch.dict(os.environ, SETTINGS),
                   mock.patch.object(sms, "send_code", lambda phone, code: self.texts.append((phone, code)))]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        auth._known.clear()
        self.addCleanup(auth._known.clear)      # other tests use the same made-up tokens
        self.client = app.test_client()

    def page(self, response):
        return response.get_data(as_text=True)

    def start(self, path="/register", **data):
        form = dict({"phone": PHONE, "password": "my-pass-1"}, **data)
        return self.client.post(path, data=form)

    def sign_up(self):
        self.start()
        response = self.client.post("/verify", data={"code": self.texts[-1][1]})
        self.assertEqual(response.status_code, 302)
        return response


class ClosedTests(Base):
    open = False

    def test_without_the_server_key_nothing_changes(self):
        for path in ("/register", "/forgot"):
            response = self.client.get(path)
            self.assertEqual((response.status_code, response.headers["Location"]), (302, "/login"), path)
            self.assertEqual(self.start(path).status_code, 302)
        self.assertEqual(self.texts, [])
        html = self.page(self.client.get("/login"))
        self.assertNotIn('href="/register"', html)
        self.assertNotIn('href="/forgot"', html)
        self.assertIn("حساب کاربری را مدیر سایت به شما می‌دهد", html)


class SignUpTests(Base):
    def test_the_login_page_offers_sign_up(self):
        html = self.page(self.client.get("/login"))
        self.assertIn('href="/register"', html)
        self.assertIn('href="/forgot"', html)

    def test_the_pages_open_without_signing_in_and_load_nothing_from_outside(self):
        for path in ("/register", "/forgot"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            html = self.page(response)
            self.assertNotIn('href="http', html)
            self.assertNotIn('src="http', html)
            self.assertIn('data-en="Send me the code"', html)

    def test_bad_input_sends_no_sms(self):
        for data, message in (({"phone": "02188888888"}, "شماره موبایل درست نیست"),
                              ({"password": "12345"}, "دست‌کم ۶"),
                              ({"email": "not-an-email"}, "ایمیل درست نیست")):
            response = self.start(**data)
            self.assertEqual(response.status_code, 400, data)
            self.assertIn(message, self.page(response))
        self.assertEqual(self.texts, [])

    def test_whole_sign_up(self):
        response = self.start(phone="+98 912 345 6789", password="رمز۱۲۳۴۵", email="a@b.co")
        self.assertEqual((response.status_code, response.headers["Location"]), (302, "/verify"))
        cookie = response.headers["Set-Cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertNotIn(self.texts[0][1] + ";", cookie)        # the code is not in the browser
        self.assertEqual(self.texts[0][0], PHONE)

        html = self.page(self.client.get("/verify"))
        self.assertIn("0912***6789", html)
        self.assertNotIn(self.texts[0][1], html)

        response = self.client.post("/verify", data={"code": "00000"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("کد درست نیست", self.page(response))
        self.assertNotIn(PHONE, self.fake.users)

        # typed on a Persian keyboard
        persian = self.texts[0][1].translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
        response = self.client.post("/verify", data={"code": persian})
        self.assertEqual(response.headers["Location"], "/profile?welcome=1")
        self.assertEqual(self.fake.users[PHONE]["password"], "رمز12345")

        # the profile comes first
        response = self.client.get("/")
        self.assertEqual((response.status_code, response.headers["Location"]), (302, "/profile"))
        html = self.page(self.client.get("/profile"))
        for field in ('name="full_name"', 'name="job"', 'name="education"', 'name="age"'):
            self.assertIn(field, html)

        good = {"full_name": "Sara Ahmadi", "job": "دامپزشک", "education": "dvm", "age": "۳۲", "email": ""}
        for key, value, message in (("full_name", "a", "نام و نام خانوادگی را"), ("job", "", "شغل خود را"),
                                    ("education", "x", "تحصیلات خود را"), ("age", "7", "سن را به عدد")):
            response = self.client.post("/profile", data=dict(good, **{key: value}))
            self.assertEqual(response.status_code, 400, key)
            self.assertIn(message, self.page(response))
        self.assertEqual(self.fake.profiles, {})

        response = self.client.post("/profile", data=good)
        self.assertEqual(response.headers["Location"], "/")
        self.assertEqual(self.fake.profiles[PHONE]["age"], 32)
        self.assertEqual(self.client.get("/").headers["Location"], "/waiting")

        # and later the number is the user name, however it is written
        for name in (PHONE, "9123456789", "۰۹۱۲۳۴۵۶۷۸۹"):
            client = app.test_client()
            response = client.post("/login", data={"username": name, "password": "رمز۱۲۳۴۵"})
            self.assertEqual(response.status_code, 302, name)

    def test_no_access_before_payment(self):
        self.sign_up()
        profile = {"full_name": "Sara Ahmadi", "job": "vet", "education": "dvm", "age": "30"}
        for with_profile in (False, True):
            if with_profile:
                self.client.post("/profile", data=profile)
            # every page and every dose of the app, whatever its address
            for rule in app.url_map.iter_rules():
                path = rule.rule.replace("<path:name>", "Meloxicam").replace("<name>", "Meloxicam") \
                    .replace("<username>", "vet").replace("<action>", "disable")
                if "<" in path or path in account.BEFORE_PAYMENT or path in PUBLIC:
                    continue
                method = "GET" if "GET" in rule.methods else "POST"
                response = self.client.open(path, method=method)
                if path.startswith("/api/"):
                    self.assertEqual((response.status_code, response.get_json()),
                                     (403, {"error": "awaiting payment"}), path)
                else:
                    self.assertEqual(response.status_code, 302, path)
                    self.assertIn(response.headers["Location"], ("/waiting", "/profile"), path)
        html = self.page(self.client.get("/waiting"))
        self.assertIn("به محض اینکه درگاه پرداخت نصب شد، برایتان پیامک می‌آید", html)
        self.assertIn(PHONE, html)
        self.assertEqual(self.client.get("/profile").status_code, 200)

        # signing in again changes nothing
        other = app.test_client()
        other.post("/login", data={"username": PHONE, "password": "my-pass-1"})
        self.assertEqual(other.get("/").headers["Location"], "/waiting")
        self.assertEqual(other.get("/api/drugs").status_code, 403)

        # paid: the waiting page lets them in at once
        self.fake.users[PHONE]["awaiting_payment"] = False
        self.assertEqual(self.client.get("/waiting").headers["Location"], "/")
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn('href="/profile"', self.page(response))
        self.assertEqual(self.client.get("/api/drugs").status_code, 200)

    def test_accounts_from_the_admin_are_not_held_up(self):
        client = signed_in_client()
        self.assertEqual(client.get("/").status_code, 200)
        self.assertEqual(client.get("/api/drugs").status_code, 200)
        self.assertEqual(client.get("/waiting").headers["Location"], "/")

    def test_nothing_promises_a_free_month(self):
        for path in ("/login", "/register"):
            html = self.page(self.client.get(path))
            self.assertNotIn("رایگان", html)
            self.assertIn("به محض نصب درگاه پرداخت، برایتان پیامک می‌آید", html)

    def test_errors_from_the_database_are_explained(self):
        for code, status, message in (("too_soon", 429, "۹۰ ثانیه"), ("too_many", 429, "زیاد شده"),
                                      ("daily_cap", 429, "فردا"), ("not_server", 400, "در دسترس نیست")):
            self.fake.refuse = code
            response = self.start()
            self.assertEqual(response.status_code, status, code)
            self.assertIn(message, self.page(response))
        self.fake.refuse = None
        self.fake.users[PHONE] = dict(self.fake.users["vet"])
        self.assertIn("قبلاً حساب ساخته شده", self.page(self.start()))

    def test_sms_failure_is_said(self):
        with mock.patch.object(sms, "send_code", side_effect=sms.NotSent()):
            response = self.start()
        self.assertEqual(response.status_code, 502)
        self.assertIn("پیامک فرستاده نشد", self.page(response))

    def test_resend(self):
        self.start()
        response = self.client.post("/verify/resend")
        self.assertEqual(response.headers["Location"], "/verify?sent=1")
        self.assertEqual(len(self.texts), 2)
        self.assertNotEqual(self.texts[0][1], self.texts[1][1])
        self.assertIn("کد تازه فرستاده شد", self.page(self.client.get("/verify?sent=1")))
        self.fake.refuse = "too_soon"
        self.assertEqual(self.client.post("/verify/resend").status_code, 429)

    def test_verify_needs_a_started_sign_up(self):
        for response in (self.client.get("/verify"), self.client.post("/verify", data={"code": "12345"}),
                         self.client.post("/verify/resend")):
            self.assertEqual(response.headers["Location"], "/register")
        self.client.set_cookie("vd_code", "signup.hello.1.t1")
        self.assertEqual(self.client.get("/verify").headers["Location"], "/register")

    def test_forgotten_password(self):
        self.sign_up()
        other = app.test_client()
        response = other.post("/forgot", data={"phone": PHONE, "password": "brand-new-1"})
        self.assertEqual(response.headers["Location"], "/verify")
        response = other.post("/verify", data={"code": self.texts[-1][1]})
        self.assertEqual(response.headers["Location"], "/")
        self.assertEqual(self.fake.users[PHONE]["password"], "brand-new-1")
        missing = app.test_client().post("/forgot", data={"phone": "09350000000", "password": "brand-new-1"})
        self.assertIn("حسابی با این شماره پیدا نشد", self.page(missing))

    def test_change_password_on_the_profile(self):
        self.sign_up()
        self.client.post("/profile", data={"full_name": "Sara Ahmadi", "job": "vet", "education": "dvm",
                                           "age": "30"})
        self.fake.users[PHONE]["access_until"] = "2027-01-25T10:00:00+00:00"
        html = self.page(self.client.get("/profile"))
        self.assertIn(PHONE, html)
        self.assertIn('data-date="2027-01-25', html)
        response = self.client.post("/profile/password", data={"old": "wrong", "new": "another-1"})
        self.assertIn("رمز فعلی درست نیست", self.page(response))
        response = self.client.post("/profile/password", data={"old": "my-pass-1", "new": "another-1"})
        self.assertEqual(response.headers["Location"], "/profile?password=1")
        self.assertEqual(self.fake.users[PHONE]["password"], "another-1")

    def test_accounts_made_by_the_admin_have_no_profile(self):
        # they may be shared by a group (the trial accounts)
        client = signed_in_client()
        self.assertEqual(client.get("/profile").headers["Location"], "/")
        self.assertEqual(client.post("/profile", data={}).headers["Location"], "/")
        self.assertEqual(client.post("/profile/password", data={}).headers["Location"], "/")
        response = client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('href="/profile"', self.page(response))

    def test_profile_needs_signing_in(self):
        self.assertEqual(self.client.get("/profile").headers["Location"], "/login")


class SmsTests(unittest.TestCase):
    def answer(self, record):
        body = io.BytesIO(json.dumps({"recId": record, "status": "reason"}).encode())
        with mock.patch.dict(os.environ, SETTINGS), \
                mock.patch("urllib.request.urlopen", return_value=body) as urlopen:
            sms.send_code(PHONE, "12345")
        return urlopen.call_args[0][0]

    def test_request(self):
        request = self.answer(3741437414)
        self.assertEqual(request.full_url, sms.URL + "secret-token")
        self.assertEqual(json.loads(request.data),
                         {"bodyId": int(sms.BODY_ID), "to": PHONE, "args": ["12345"]})

    def test_the_whole_address_may_be_given_as_the_token(self):
        body = io.BytesIO(json.dumps({"recId": 3741437414}).encode())
        with mock.patch.dict(os.environ, {**SETTINGS, "MELIPAYAMAK_TOKEN": " %ssecret-token/ " % sms.URL}), \
                mock.patch("urllib.request.urlopen", return_value=body) as urlopen:
            sms.send_code(PHONE, "12345")
        self.assertEqual(urlopen.call_args[0][0].full_url, sms.URL + "secret-token")

    def answers(self, *records):
        """Sends a code while the service gives these answers; returns the requests it got."""
        bodies = [io.BytesIO(json.dumps({"recId": r, "status": "reason"}).encode()) for r in records]
        with mock.patch.dict(os.environ, SETTINGS), self.assertLogs("sms", "WARNING"), \
                mock.patch("urllib.request.urlopen", side_effect=bodies) as urlopen:
            try:
                sms.send_code(PHONE, "12345")
                self.sent = True
            except sms.NotSent:
                self.sent = False
        return [call[0][0] for call in urlopen.call_args_list]

    def test_error_codes_are_not_success(self):
        for record in (0, -4, 35, None, ""):
            self.assertEqual(len(self.answers(record, record)), 2)
            self.assertFalse(self.sent, record)

    def test_own_line_when_the_pattern_is_refused(self):
        first, second = self.answers(None, 3741437414)
        self.assertTrue(self.sent)
        self.assertEqual(first.full_url, sms.URL + "secret-token")
        self.assertEqual(second.full_url, sms.LINE_URL + "secret-token")
        self.assertEqual(json.loads(second.data),
                         {"from": sms.LINE, "to": PHONE, "text": sms.LINE_TEXT % "12345"})

    def test_no_second_message_after_a_timeout(self):
        with mock.patch.dict(os.environ, SETTINGS), self.assertLogs("sms", "WARNING"), \
                mock.patch("urllib.request.urlopen", side_effect=TimeoutError) as urlopen, \
                self.assertRaises(sms.NotSent):
            sms.send_code(PHONE, "12345")
        self.assertEqual(urlopen.call_count, 1)

    def test_the_token_never_reaches_the_log(self):
        with mock.patch.dict(os.environ, SETTINGS), \
                mock.patch("urllib.request.urlopen", side_effect=OSError("secret-token")), \
                self.assertLogs("sms", "WARNING") as logs, self.assertRaises(sms.NotSent):
            sms.send_code(PHONE, "12345")
        self.assertNotIn("secret-token", "".join(logs.output))


if __name__ == "__main__":
    unittest.main()
