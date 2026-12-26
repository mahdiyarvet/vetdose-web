"""
Passes VetDose Pro's payment calls on to ZarinPal. Runs on the host in Iran, not on Render.

ZarinPal only takes calls from the server addresses registered for the gateway, and Render has no
address of its own. This host has one. Two addresses are passed on and nothing else, and only for
a caller who knows the key in relay_key.txt beside this file (on Render: ZARINPAL_RELAY_KEY).
"""
import hmac
import os
import urllib.error
import urllib.request

ZARINPAL = "https://payment.zarinpal.com"
PATHS = ("/pg/v4/payment/request.json", "/pg/v4/payment/verify.json")
KEY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "relay_key.txt")


def key():
    try:
        with open(KEY_FILE, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def application(environ, start_response):
    def answer(status, body):
        start_response(status, [("Content-Type", "application/json"), ("Content-Length", str(len(body)))])
        return [body]

    path, expected = environ.get("PATH_INFO", ""), key()
    if environ["REQUEST_METHOD"] != "POST" or path not in PATHS:
        return answer("404 Not Found", b"{}")
    given = environ.get("HTTP_X_RELAY_KEY", "")
    if len(expected) < 32 or not hmac.compare_digest(given.encode(), expected.encode()):
        return answer("403 Forbidden", b"{}")
    size = int(environ.get("CONTENT_LENGTH") or 0)
    if size > 10000:
        return answer("413 Payload Too Large", b"{}")
    call = urllib.request.Request(ZARINPAL + path, data=environ["wsgi.input"].read(size), method="POST",
                                  headers={"Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(call, timeout=8) as response:
            return answer("200 OK", response.read())
    except urllib.error.HTTPError as e:         # a refusal, with its reason
        return answer(f"{e.code} Refused", e.read())
    except OSError:
        return answer("502 Bad Gateway", b"{}")
