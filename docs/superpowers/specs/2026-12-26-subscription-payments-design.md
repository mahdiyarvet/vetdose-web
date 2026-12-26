# Subscription payments (ZarinPal): short design

Approved by the vet in chat on 2026-12-26.

**Why.** People can sign up, but the calculator stays closed until they buy. Buying has to work
without the vet doing anything by hand.

**What people see**
1. `/pricing`: public, plans of 1, 6 and 12 months with prices (eNamad wants prices before login).
2. Sign up or sign in, choose a plan, `/buy` shows the pre-invoice, then ZarinPal's page.
3. ZarinPal sends them to `/pay/callback`. The server verifies the payment; the calculator opens at once.
4. Someone whose subscription ended can still sign in, sees only the buying pages, and renews.
   Renewing early adds to the days that are left.
5. The admin panel lists the payments. The terms have a section on buying.

**Rules**
- Price and plan come from the server (`payment.PLANS`), never from the browser.
- Access is given only after ZarinPal's `verify` says 100 or 101 for the stored amount, and once per payment.
- A payment whose return was lost is verified again when the person next opens `/waiting` or `/buy`.
- The pay button is off until prices, `VD_SERVER_KEY` and `ZARINPAL_MERCHANT_ID` (Render) are all set.
- The sandbox gives access for pretend money, so it never runs on the live host.
- Accounts made by the admin, including the 20 trial accounts, behave as before.

**Approaches considered**
- Payment calls through the vet's PythonHost account (chosen; `tools/pay_relay`): ZarinPal only accepts
  registered server IPs, at most 5, and Render's are shared ranges. No extra cost.
- Dedicated IPs on Render: simplest, but paid. Moving the whole site to Iran: also paid.

**Not now:** favourites and quick-select, discount codes, automatic renewal.

**Waiting for the vet:** prices, refund policy, eNamad, tax code, ZarinPal account, text of the "payment is open" SMS.

**Before it can go live**
1. Prices in `payment.PLANS`, publish, then the eNamad request and the ZarinPal gateway (the vet).
2. Put `tools/pay_relay` on the host in Iran, with a public address, a valid certificate and its key file.
3. On Render: `ZARINPAL_MERCHANT_ID`, `ZARINPAL_URL`, `ZARINPAL_RELAY_KEY`. The vet enters the secrets.
4. One real small purchase, then the SMS to everyone who is waiting.
