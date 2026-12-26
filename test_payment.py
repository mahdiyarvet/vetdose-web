"""
Buying a subscription.  Run with:  python -m unittest

No money moves: fakes stand in for ZarinPal and for the database.
"""

import importlib.util
import io
import json
import os
import unittest
import urllib.error
from unittest import mock

from werkzeug.test import Client

import auth
import payment
from app import app
from test_account import PHONE, Base, PhoneBackend
from test_auth import signed_in_client

MERCHANT = "12345678-1234-1234-1234-123456789012"
PRICES = {"m1": 100000, "m6": 500000, "m12": 900000}
END = "2027-01-26T10:00:00+00:00"


class PayBackend(PhoneBackend):
    """PhoneBackend plus the payment functions of the database."""
    def reset(self):
        super().reset()
        self.payments = []
        self.given = []          # months given, one entry per payment

    def _user(self, name):
        user = super()._user(name)
        user["access_ended"] = self.users[name].get("over", False)
        user["awaiting_payment"] = user["awaiting_payment"] or user["access_ended"]
        return user

    def payment_start(self, token, plan, months, rial):
        self.payments.append({"username": self.sessions[token], "plan": plan, "months": months,
                              "amount_rial": rial, "authority": None, "status": "open", "ref_id": None})
        return len(self.payments)

    def payment_opened(self, number, authority):
        self.payments[number - 1]["authority"] = authority

    def payment_get(self, authority):
        return next((dict(p) for p in self.payments if p["authority"] == authority), None)

    def payment_unsettled(self, token):
        return [dict(p) for p in self.payments if p["username"] == self.sessions[token] and p["status"] == "open"]

    def payment_cancel(self, authority):
        for p in self.payments:
            if p["authority"] == authority and p["status"] == "open":
                p["status"] = "canceled"

    def payment_finish(self, authority, ref, card):
        p = next(p for p in self.payments if p["authority"] == authority)
        if p["status"] != "paid":
            p.update(status="paid", ref_id=ref, access_until=END)
            self.given.append(p["months"])
            self.users[p["username"]].update(awaiting_payment=False, over=False, access_until=END)
        return dict(p)

    def admin_payments(self, token):
        self._admin(token)
        return [p for p in self.payments if p["status"] == "paid"]


class ZarinPal:
    """Answers like the real gateway; keeps what it was asked."""
    def __init__(self):
        self.calls = []
        self.paid = set()
        self.verified = set()
        self.down = False

    def urlopen(self, request, timeout):
        body = json.loads(request.data)
        self.calls.append((request.full_url, body))
        if self.down:
            raise TimeoutError()
        if request.full_url.endswith("/request.json"):
            return self.answer(code=100, authority="A%035d" % len(self.calls))
        if body["authority"] not in self.paid:
            error = io.BytesIO(json.dumps({"data": [], "errors": {"code": -51, "message": "x"}}).encode())
            raise urllib.error.HTTPError(request.full_url, 401, "x", {}, error)
        code = 101 if body["authority"] in self.verified else 100
        self.verified.add(body["authority"])
        return self.answer(code=code, ref_id=987654, card_pan="502229******5995")

    def answer(self, **data):
        return io.BytesIO(json.dumps({"data": data, "errors": []}).encode())


class PayBase(Base):
    settings = {"ZARINPAL_MERCHANT_ID": MERCHANT}
    prices = PRICES

    def setUp(self):
        super().setUp()
        self.fake = PayBackend()
        self.gateway = ZarinPal()
        plans = {key: dict(plan, toman=self.prices.get(key)) for key, plan in payment.PLANS.items()}
        clean = {k: v for k, v in os.environ.items() if not k.startswith("ZARINPAL_") and k != "RENDER"}
        for p in (mock.patch.object(auth, "backend", self.fake), mock.patch.object(payment, "PLANS", plans),
                  mock.patch.dict(os.environ, dict(clean, **self.settings), clear=True),
                  mock.patch("urllib.request.urlopen", self.gateway.urlopen)):
            p.start()
            self.addCleanup(p.stop)
        self.fake.users[PHONE] = {"password": "my-pass-1", "display_name": None, "is_admin": False,
                                  "is_active": True, "email": None, "awaiting_payment": True}
        self.fake.profiles[PHONE] = {"full_name": "Sara Ahmadi", "job": "vet", "education": "dvm", "age": 30}
        self.client = signed_in_client(PHONE, "my-pass-1")

    def buy(self, plan="m6"):
        """Starts a purchase; returns ZarinPal's number for it."""
        response = self.client.post("/buy", data={"plan": plan})
        self.assertEqual(response.status_code, 302, self.page(response)[:200])
        self.assertTrue(response.headers["Location"].startswith("https://payment.zarinpal.com/pg/StartPay/A"))
        return response.headers["Location"].rsplit("/", 1)[1]

    def back(self, authority, status="OK", client=None):
        return (client or self.client).get(f"/pay/callback?Authority={authority}&Status={status}")


class BuyingTests(PayBase):
    def test_whole_purchase(self):
        self.assertEqual(self.client.get("/").headers["Location"], "/waiting")
        self.assertIn('href="/buy?plan=m6"', self.page(self.client.get("/waiting")))
        html = self.page(self.client.get("/buy?plan=m6"))
        for text in ("۵۰۰٬۰۰۰ تومان", "500,000 toman", "Sara Ahmadi", PHONE, "پرداخت با زرین‌پال", 'href="/terms"'):
            self.assertIn(text, html)
        self.assertEqual(self.gateway.calls, [])

        authority = self.buy()
        url, body = self.gateway.calls[0]
        self.assertEqual(url, "https://payment.zarinpal.com/pg/v4/payment/request.json")
        self.assertEqual((body["merchant_id"], body["amount"], body["currency"], body["callback_url"]),
                         (MERCHANT, 5000000, "IRR", "https://vetdosepro.ir/pay/callback"))
        self.assertEqual(self.client.get("/api/drugs").status_code, 403)

        self.gateway.paid.add(authority)
        html = self.page(self.back(authority))
        self.assertIn("پرداخت انجام شد", html)
        self.assertIn("987654", html)
        self.assertNotIn(PHONE, html)
        self.assertNotIn("googletagmanager", html)
        self.assertEqual(self.gateway.calls[-1][1]["amount"], 5000000)
        self.assertEqual(self.fake.given, [6])
        # open at once, without waiting for the cache
        self.assertEqual(self.client.get("/api/drugs").status_code, 200)
        self.assertEqual(self.client.get("/").status_code, 200)
        # reloading the result gives nothing more
        self.assertEqual(self.back(authority).status_code, 200)
        self.assertEqual(self.fake.given, [6])

    def test_the_price_comes_from_the_server(self):
        self.client.post("/buy", data={"plan": "m1", "amount": "10", "toman": "1", "months": "36"})
        self.assertEqual(self.fake.payments[0]["amount_rial"], 1000000)
        self.assertEqual(self.fake.payments[0]["months"], 1)
        self.assertEqual(self.client.post("/buy", data={"plan": "m99"}).headers["Location"], "/pricing")

    def test_a_made_up_return_opens_nothing(self):
        authority = self.buy()
        self.assertIn("پرداخت انجام نشد", self.page(self.back(authority)))      # says OK, but nothing was paid
        for query in ("", "?Authority=A0000000000000000000000000000000000x&Status=OK", "?Authority=<x>&Status=OK"):
            self.assertEqual(self.client.get("/pay/callback" + query).headers["Location"], "/pricing", query)
        self.assertEqual(self.fake.given, [])
        self.assertEqual(self.client.get("/api/drugs").status_code, 403)

    def test_canceled(self):
        authority = self.buy()
        calls = len(self.gateway.calls)
        html = self.page(self.back(authority, "NOK"))
        self.assertIn("پرداخت انجام نشد", html)
        self.assertIn('href="/buy?plan=m6"', html)
        self.assertEqual(len(self.gateway.calls), calls)
        self.client.get("/waiting")                       # and it is not asked about again
        self.assertEqual(len(self.gateway.calls), calls)
        # money taken after all: "check again" finds it
        self.gateway.paid.add(authority)
        self.assertIn("پرداخت انجام شد", self.page(self.back(authority)))

    def test_paid_but_never_came_back(self):
        authority = self.buy("m1")
        self.gateway.paid.add(authority)
        self.assertEqual(self.client.get("/waiting").headers["Location"], "/")
        self.assertEqual(self.fake.given, [1])

    def test_paid_a_moment_ago_in_another_server_process(self):
        self.client.get("/waiting")                       # this process remembers "not paid"
        self.fake.users[PHONE].update(awaiting_payment=False, access_until=END)
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_not_charged_twice_when_the_way_back_was_lost(self):
        self.gateway.paid.add(self.buy("m1"))
        self.assertEqual(self.client.get("/buy?plan=m1").headers["Location"], "/profile?bought=1")
        self.assertIn("پرداخت شما ثبت شد", self.page(self.client.get("/profile?bought=1")))

    def test_verified_before_but_our_note_was_lost(self):
        authority = self.buy("m1")
        self.gateway.paid.add(authority)
        self.gateway.verified.add(authority)              # ZarinPal now answers 101
        self.assertIn("پرداخت انجام شد", self.page(self.back(authority)))
        self.assertEqual(self.fake.given, [1])

    def test_back_in_another_browser(self):
        authority = self.buy()
        self.gateway.paid.add(authority)
        self.assertIn("پرداخت انجام شد", self.page(self.back(authority, client=app.test_client())))
        self.assertEqual(self.client.get("/api/drugs").status_code, 200)

    def test_zarinpal_out_of_reach(self):
        authority = self.buy()
        self.gateway.down = True
        with self.assertLogs("payment", "WARNING"):
            response = self.client.post("/buy", data={"plan": "m6"})
        self.assertEqual(response.status_code, 502)
        self.assertIn("پولی کم نشده است", self.page(response))
        with self.assertLogs("payment", "WARNING"):
            response = self.back(authority)
        self.assertEqual(response.status_code, 503)
        self.assertIn("دوباره پرداخت نکنید", self.page(response))
        self.assertIn("Authority=" + authority, self.page(response))
        with self.assertLogs("payment", "WARNING"):
            self.assertEqual(self.client.get("/waiting").status_code, 200)

    def test_renewal_after_the_end(self):
        self.fake.users[PHONE].update(awaiting_payment=False, over=True, access_until="2026-12-01T00:00:00+00:00")
        client = signed_in_client(PHONE, "my-pass-1")
        self.assertEqual(client.get("/").headers["Location"], "/waiting")
        self.assertEqual(client.get("/api/drugs").status_code, 403)
        self.assertIn("اشتراک شما تمام شده است", self.page(client.get("/waiting")))
        self.assertIn("بلافاصله بعد از پرداخت", self.page(client.get("/buy?plan=m1")))

    def test_early_renewal(self):
        self.fake.users[PHONE].update(awaiting_payment=False, access_until=END)
        auth._known.clear()
        self.assertIn('href="/pricing"', self.page(self.client.get("/profile")))
        html = self.page(self.client.get("/buy?plan=m1"))
        self.assertIn("بعد از پایان اشتراک فعلی", html)
        self.assertIn('data-date="2027-01-26', html)

    def test_other_accounts_have_nothing_to_buy(self):
        for name, password in (("vet", "secret-pass"), ("boss", "boss-pass")):
            client = signed_in_client(name, password)
            self.assertEqual(client.get("/buy?plan=m1").headers["Location"], "/")
            self.assertEqual(client.post("/buy", data={"plan": "m1"}).headers["Location"], "/")
            self.assertNotIn("/buy", self.page(client.get("/pricing")))
        self.assertEqual(self.gateway.calls, [])

    def test_price_list_for_visitors(self):
        response = app.test_client().get("/pricing")
        self.assertEqual(response.status_code, 200)
        html = self.page(response)
        for text in ("۱۰۰٬۰۰۰", "۵۰۰٬۰۰۰", "۹۰۰٬۰۰۰", 'href="/register"'):
            self.assertIn(text, html)
        self.assertNotIn("به‌زودی", html)
        self.assertEqual(app.test_client().get("/buy?plan=m1").status_code, 302)
        for path in ("/login", "/register", "/dose-calculator"):
            self.assertNotIn("پیامک می‌آید", self.page(app.test_client().get(path)), path)

    def test_the_admin_sees_the_payments(self):
        authority = self.buy()
        self.gateway.paid.add(authority)
        self.back(authority)
        response = signed_in_client("boss", "boss-pass").get("/api/admin/payments")
        self.assertEqual([p["amount_rial"] for p in response.get_json()], [5000000])
        self.assertEqual(signed_in_client().get("/api/admin/payments").status_code, 403)


class ClosedGatewayTests(PayBase):
    settings = {}

    def test_prices_show_but_nobody_can_pay(self):
        self.assertIn("پرداخت اینترنتی به‌زودی باز می‌شود", self.page(self.client.get("/pricing")))
        html = self.page(self.client.get("/buy?plan=m1"))
        self.assertIn("۱۰۰٬۰۰۰ تومان", html)
        self.assertNotIn("<form class=\"login-form\"", html)
        self.assertEqual(self.client.post("/buy", data={"plan": "m1"}).status_code, 503)
        self.assertIn("به محض اینکه درگاه پرداخت نصب شد", self.page(self.client.get("/waiting")))
        self.assertEqual((self.gateway.calls, self.fake.payments), ([], []))


class NoPricesTests(PayBase):
    prices = {}

    def test_nothing_is_for_sale(self):
        self.assertFalse(payment.ready())
        self.assertIn("قیمت‌ها به‌زودی اعلام می‌شود", self.page(self.client.get("/pricing")))
        self.assertEqual(self.client.get("/buy?plan=m1").headers["Location"], "/pricing")
        self.assertNotIn('href="/pricing"', self.page(self.client.get("/login")))


class RelayTests(PayBase):
    """tools/pay_relay, which runs on the host in Iran."""
    def setUp(self):
        super().setUp()
        spec = importlib.util.spec_from_file_location("pay_relay", "tools/pay_relay/passenger_wsgi.py")
        self.relay = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.relay)
        self.web = Client(self.relay.application)

    def post(self, path="/pg/v4/payment/request.json", key="k" * 40, **more):
        return self.web.post(path, json={"amount": 1}, headers={"X-Relay-Key": key}, **more)

    def test_passes_on_only_what_it_should(self):
        with mock.patch.object(self.relay, "key", return_value="k" * 40):
            answer = self.post()
            self.assertEqual((answer.status_code, answer.json["data"]["code"]), (200, 100))
            self.assertEqual(self.gateway.calls[-1][0], "https://payment.zarinpal.com/pg/v4/payment/request.json")
            self.gateway.calls.clear()
            self.assertEqual(self.post(key="wrong").status_code, 403)
            self.assertEqual(self.post(key="").status_code, 403)
            self.assertEqual(self.post(path="/pg/v4/payment/unVerified.json").status_code, 404)
            self.assertEqual(self.web.get("/pg/v4/payment/request.json").status_code, 404)
        with mock.patch.object(self.relay, "key", return_value=""):
            self.assertEqual(self.post(key="").status_code, 403)      # no key set: closed
        self.assertEqual(self.gateway.calls, [])

    def test_zarinpals_refusal_comes_through(self):
        with mock.patch.object(self.relay, "key", return_value="k" * 40):
            answer = self.web.post("/pg/v4/payment/verify.json", json={"authority": "A1"}, headers={"X-Relay-Key": "k" * 40})
        self.assertEqual((answer.status_code, answer.json["errors"]["code"]), (401, -51))


class SandboxTests(unittest.TestCase):
    def test_pretend_money_never_works_on_the_live_host(self):
        with mock.patch.dict(os.environ, {"ZARINPAL_SANDBOX": "1", "ZARINPAL_MERCHANT_ID": ""}):
            with mock.patch.dict(os.environ, {"RENDER": "true"}):
                self.assertFalse(payment.sandbox())
                self.assertEqual(payment.merchant(), "")
            os.environ.pop("RENDER", None)
            self.assertTrue(payment.sandbox())


if __name__ == "__main__":
    unittest.main()
