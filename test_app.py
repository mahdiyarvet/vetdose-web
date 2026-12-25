"""
Run with:  python -m unittest
"""

import csv
import os
import tempfile
import json
import re
import unittest
import unittest.mock
from xml.etree import ElementTree

from app import DRUGS, EXOTIC, app
from test_auth import signed_in_client
from default_doses import load_default_doses

HEADER = "drug,species,route,dose_low,dose_high,unit,frequency,note,approved\n"


class AppTests(unittest.TestCase):
    def setUp(self):
        self.client = signed_in_client()

    def test_pages_and_static_files(self):
        for url in ("/", "/api/drugs", "/sw.js", "/manifest.json",
                    "/static/app.js", "/static/calc.js", "/static/style.css"):
            with self.client.get(url) as response:
                self.assertEqual(response.status_code, 200, url)

    def test_cache_rules(self):
        # versioned static files may be kept for a year; pages and the service worker never
        cases = {"/static/style.css?v=28": "public, max-age=31536000, immutable",
                 "/static/fonts/vazirmatn-400.woff2?v=1": "public, max-age=31536000, immutable",
                 "/static/tabler-icons.css": "public, max-age=86400",
                 "/": "private, no-cache", "/sw.js": "no-cache", "/api/drugs": "private, no-cache"}
        for url, rule in cases.items():
            with self.client.get(url) as response:
                self.assertEqual(response.headers.get("Cache-Control"), rule, url)

    def test_search_engine_files_are_public(self):
        anonymous = app.test_client()
        robots = anonymous.get("/robots.txt")
        self.assertEqual((robots.status_code, robots.mimetype), (200, "text/plain"))
        self.assertIn("Sitemap: https://vetdosepro.ir/sitemap.xml", robots.get_data(as_text=True))
        sitemap = anonymous.get("/sitemap.xml")
        self.assertEqual((sitemap.status_code, sitemap.mimetype), (200, "application/xml"))
        for loc in ElementTree.fromstring(sitemap.data).iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc"):
            path = loc.text.removeprefix("https://vetdosepro.ir")
            self.assertEqual(anonymous.get(path).status_code, 200, path)
        # the calculator and its data stay behind the sign-in
        self.assertEqual(anonymous.get("/").status_code, 302)
        self.assertEqual(anonymous.get("/api/drugs").status_code, 401)

    def test_intro_page_is_public_and_shows_no_drug(self):
        anonymous = app.test_client()
        response = anonymous.get("/dose-calculator")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('<link rel="canonical" href="https://vetdosepro.ir/dose-calculator"/>', html)
        self.assertIn('href="/login"', html)
        self.assertIn('href="/dose-calculator"', anonymous.get("/login").get_data(as_text=True))
        # the counts it states are the real ones, and the paid data stays behind the sign-in
        fa = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
        self.assertIn(str(len(DRUGS)).translate(fa) + " دارو", html)
        self.assertIn(str(len(EXOTIC.drugs)).translate(fa) + " دارو", html)
        for name in DRUGS:
            self.assertNotRegex(html, r"\b" + re.escape(name) + r"\b")

    def test_terms_page_is_public_and_linked(self):
        # the terms must be readable before signing in, and every page links to them
        anonymous = app.test_client()
        with anonymous.get("/terms") as response:
            self.assertEqual(response.status_code, 200)
            html = response.get_data(as_text=True)
            self.assertIn("شرایط استفاده", html)
            self.assertIn("Terms of Use", html)
        for page, client in (("/login", anonymous), ("/", self.client)):
            html = client.get(page).get_data(as_text=True)
            self.assertIn('href="/terms"', html, page)
            self.assertIn("© 2026 VetDose Pro", html, page)

    def test_every_icon_used_is_in_the_small_icon_font(self):
        # static/tabler-icons.css keeps only the icons the site uses (tools/subset_icons.py);
        # a new icon must be added there or it shows as an empty box
        import sys
        sys.path.insert(0, "tools")
        import subset_icons
        css = open("static/tabler-icons.css", encoding="utf-8").read()
        have = set(dict(subset_icons.ICON.findall(css)))
        missing = subset_icons.used_icons(subset_icons.full_icons()) - have
        self.assertFalse(missing, "run python tools/subset_icons.py for: %s" % sorted(missing))
        self.assertLess(os.path.getsize("static/fonts/tabler-icons.woff2"), 60_000)

    def test_no_external_files(self):
        # CDNs time out on Iranian networks
        html = self.client.get("/").get_data(as_text=True)
        self.assertNotRegex(html, r'(?:src|href)="https?://')

    def test_book_warnings_reach_the_calculator(self):
        data = self.client.get("/api/drug/Xylazine").get_json()
        cattle = next(s for s in data["species"] if s["key"] == "CATTLE")
        self.assertIn("20 mg/mL", " ".join(cattle["warnings"]))

    def test_notice_mechanism_withholds_doses(self):
        # DATA_NOTICES is empty now (the wrong text of Lidocaine, Pentobarbital and Praziquantel was replaced
        # by the book's); the mechanism must still work for any entry added later
        import app as app_module
        notice = {"fa": "x", "en": "y"}
        with unittest.mock.patch.dict(app_module.DATA_NOTICES, {"Enrofloxacin": notice}):
            data = self.client.get("/api/drug/Enrofloxacin").get_json()
            self.assertEqual(data["data_notice"], notice)
            self.assertFalse([d for s in data["species"] for d in s["book_doses"]])
        self.assertIsNone(self.client.get("/api/drug/Enrofloxacin").get_json()["data_notice"])

    def test_formerly_wrong_entries_now_have_book_doses(self):
        index = {d["name"]: d for d in self.client.get("/api/drugs").get_json()}
        for name in ("Pentobarbital", "Lidocaine, Local Anesthetic", "Praziquantel/Praziquantel Combination Products"):
            data = self.client.get("/api/drug/" + name).get_json()
            self.assertIsNone(data["data_notice"])
            self.assertTrue([d for s in data["species"] for d in s["book_doses"]], name)
            self.assertTrue(index[name]["has_dose"], name)
            self.assertNotIn("Clonidine", json.dumps(data))

    def test_drug_data(self):
        data = self.client.get("/api/drug/Enrofloxacin").get_json()
        self.assertTrue(data["species"])
        for species in data["species"]:
            self.assertIn("book_doses", species)
            self.assertTrue(all(d["approved"] for d in species["book_doses"]))
            self.assertNotIn("doses", species)


class DefaultDoseTests(unittest.TestCase):
    def load(self, text, encoding="utf-8-sig"):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "d.csv")
            with open(path, "w", encoding=encoding, newline="") as f:
                f.write(text)
            return load_default_doses(path, DRUGS)

    def test_only_approved_rows_are_served(self):
        found = self.load(HEADER
                          + "Enrofloxacin,DOGS,PO,5,20,mg,q24h,,yes\n"
                          + "Enrofloxacin,CATS,PO,5,5,mg,q24h,,\n")
        self.assertEqual(list(found), [("Enrofloxacin", "DOGS")])

    def test_drafts_are_marked_unapproved(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "d.csv")
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(HEADER + "Enrofloxacin,CATS,PO,5,5,mg,q24h,,\n")
            found = load_default_doses(path, DRUGS, include_drafts=True)
        self.assertFalse(found[("Enrofloxacin", "CATS")][0]["approved"])

    def test_basis_and_rate_are_checked(self):
        import app as module
        head = "drug,species,route,dose_low,dose_high,unit,basis,rate,frequency,approved\n"
        drug = next(n for n, d in module.DRUGS.items() if {"DOGS", "HORSES"} <= set(d["species"]))
        good = ["DOGS,IV,1,2,mU,kg,min,cri", "DOGS,IV,30,30,mg,m2,,q3wk", "HORSES,PO,3,3,g,animal,,q12h",
                "DOGS,IV,1,1,units,animal,min,cri", "HORSES,IV,1,1,mg,cm3,,q2wk", "DOGS,PO,2,2,mEq,kg,,q12h"]
        bad = ["HORSES,IV,30,30,mg,m2,,q3wk", "DOGS,IV,1,1,mg,kg,min,q8h", "DOGS,IV,1,1,mg,animal,hour,q8h", "DOGS,IV,1,1,mg,cm3,min,cri",
               "DOGS,IV,1,1,mg,litre,,q8h", "DOGS,IV,1,1,mg,kg,day,cri", "DOGS,IV,1,1,mg,kg,,cri"]
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "other.csv")
            with open(path, "w", encoding="utf-8-sig") as f:
                f.write(head + "".join(f'"{drug}",{row},yes\n' for row in good + bad))
            found = load_default_doses(path, module.DRUGS)
        doses = [d for group in found.values() for d in group]
        self.assertEqual(sorted((d["unit"], d["basis"], d["rate"]) for d in doses),
                         [("IU", "animal", "min"), ("g", "animal", ""), ("mEq", "kg", ""),
                          ("mU", "kg", "min"), ("mg", "cm3", ""), ("mg", "m2", "")])

    def test_rejected_doses_are_never_served(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "d.csv")
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(HEADER + "Enrofloxacin,CATS,PO,5,5,mg,q24h,,خیر\n")
            self.assertEqual(load_default_doses(path, DRUGS, include_drafts=True), {})

    def test_draft_doses_are_quoted_from_the_book(self):
        with open("data/default_doses.csv", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                text = " ".join(DRUGS[row["drug"]]["species"][row["species"]]["text"].split())
                quoted = row["source_text"].split("⟦")[1].split("⟧")[0]
                self.assertIn(" ".join(quoted.split()), text, row["drug"])

    def test_bad_rows_are_skipped(self):
        self.assertEqual(self.load(HEADER
                                   + "Nope,DOGS,PO,5,5,mg,,,yes\n"
                                   + "Enrofloxacin,DOGS,PO,20,5,mg,,,yes\n"
                                   + "Enrofloxacin,DOGS,PO,abc,,mg,,,yes\n"
                                   + "Enrofloxacin,DOGS,PO,5,5,spoon,,,yes\n"), {})

    def test_excel_on_persian_windows(self):
        text = (HEADER + "Enrofloxacin,DOGS,PO,5,,mg,,,بله\n").replace(",", ";")
        found = self.load(text, encoding="cp1256")
        self.assertEqual(found[("Enrofloxacin", "DOGS")][0]["high"], 5)


if __name__ == "__main__":
    unittest.main()
