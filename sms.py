"""
Sends the sign-up codes through MeliPayamak's shared service line (pattern SMS).

Set on the host (Render):
    MELIPAYAMAK_TOKEN     the console's API token: the last part of the address shown at
                          console.melipayamak.com > ارسال پیامک > از خط خدماتی. A secret.
    MELIPAYAMAK_BODY_ID   optional; number of the approved pattern, whose one variable is the code.
"""

import json
import logging
import os
import urllib.request

URL = "https://console.melipayamak.com/api/send/shared/"
BODY_ID = "629303"      # "کد تأیید VetDose Pro", submitted for approval on 2026-12-24
SETTINGS = ("MELIPAYAMAK_TOKEN",)

log = logging.getLogger(__name__)


class NotSent(Exception):
    """The SMS service did not take the message."""


def ready():
    return all(os.environ.get(name) for name in SETTINGS)


def send_code(phone, code):
    # the console's copy button gives the whole address; the token is its last part
    token = os.environ.get("MELIPAYAMAK_TOKEN", "").strip().rstrip("/").rsplit("/", 1)[-1]
    # errors are logged by their type only: the address holds the token
    try:
        body = {"bodyId": int(os.environ.get("MELIPAYAMAK_BODY_ID") or BODY_ID), "to": phone, "args": [code]}
        request = urllib.request.Request(URL + token, data=json.dumps(body).encode(), method="POST",
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=10) as response:
            answer = json.loads(response.read())
        record = str(answer.get("recId") or "")
    except (OSError, ValueError, AttributeError) as e:
        log.warning("MeliPayamak did not answer: %s", type(e).__name__)
        raise NotSent() from None
    # success is a long record number; an error comes back as 0 or a short code, with a reason
    if not (record.isdigit() and len(record) > 5):
        log.warning("MeliPayamak refused the message: %s %s", record[:10], str(answer.get("status"))[:200])
        raise NotSent()
