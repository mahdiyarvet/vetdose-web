"""
The exotic reference (data/exotic.json).  Run with:  python -m unittest
"""

import unittest

from app import EXOTIC, app
from test_auth import signed_in_client
from exotic import BASES, UNITS


def all_doses():
    for name, drug in EXOTIC.drugs.items():
        for species in drug["species"]:
            for dose in species["doses"]:
                yield name, species["key"], dose


class ExoticTests(unittest.TestCase):
    def setUp(self):
        self.client = signed_in_client()

    def doses(self, drug, species):
        data = self.client.get("/api/exotic/drug/" + drug).get_json()
        return next(s for s in data["species"] if s["key"] == species)["book_doses"]

    def test_every_dose_is_well_formed(self):
        for name, species, d in all_doses():
            where = (name, species, d)
            self.assertTrue(0 < d["low"] <= d["high"], where)
            self.assertIn(d["unit"], UNITS, where)
            self.assertIn(d["basis"], BASES, where)
            self.assertIn(d["rate"], ("", "min", "hour"), where)
            self.assertEqual(bool(d["rate"]), d["frequency"] == "cri", where)
            self.assertRegex(d["frequency"], r"^(once|unstated|cri|q\d+(-\d+)?(h|d|wk|mo))$", where)

    def test_every_species_is_known(self):
        for drug in EXOTIC.drugs.values():
            for s in drug["species"]:
                self.assertIn(s["key"], EXOTIC.species)

    def test_only_dose_facts_are_stored(self):
        # no book prose: notes stay short
        for name, species, d in all_doses():
            self.assertLessEqual(len(d["note"]), 220, (name, species, d["note"]))

    def test_known_doses(self):
        # checked against the printed pages
        meloxicam = self.doses("Meloxicam", "Rabbits")
        self.assertTrue(any(d["unit"] == "mg" and d["basis"] == "kg" for d in meloxicam))
        ferret = self.doses("Tetracosactide (Tetracosactrin, ACTH)", "Ferrets")
        self.assertEqual((ferret[0]["low"], ferret[0]["unit"], ferret[0]["route"]), (1.0, "µg", "IM"))
        fentanyl = self.doses("Fentanyl", "Ferrets")
        self.assertEqual({(d["low"], d["high"], d["rate"]) for d in fentanyl if d["rate"]},
                         {(10.0, 30.0, "hour"), (1.25, 5.0, "hour")})

    def test_errors_found_on_the_second_reading_stay_fixed(self):
        rat = self.doses("Benazepril", "Rats")[0]
        self.assertEqual((rat["low"], rat["high"]), (0.5, 1.0))

        dip = self.doses("Acetic acid", "Fish")[0]
        self.assertIn("30-60 SECONDS", dip["note"])

        # euthanasia doses of propofol must say so
        lethal = [d for d in self.doses("Propofol", "Amphibians") if d["low"] >= 60]
        self.assertEqual(len(lethal), 2)
        self.assertTrue(all("EUTHANASIA" in d["note"] for d in lethal))
        self.assertEqual([d["low"] for d in self.doses("Propofol", "Tiger salamanders")], [10.0])

        # doses that had landed under the wrong animal
        self.assertTrue(all(d["route"] != "Intrathecal"
                            for d in self.doses("Lidocaine (Lignocaine)", "Amphibians")))
        self.assertTrue(all(d["frequency"] != "q12-72h"
                            for d in self.doses("Chloramphenicol", "Reptiles")))
        self.assertTrue(any("Giardiasis" in d["note"]
                            for d in self.doses("Fenbendazole", "Birds")))

    def test_contraindications_and_interactions(self):
        def both(drug):
            return self.client.get("/api/exotic/drug/" + drug).get_json()

        for name, drug in EXOTIC.drugs.items():
            for key in ("contraindications", "interactions"):
                note = drug[key]
                if note is not None:
                    self.assertTrue(note["fa"] and note["en"], (name, key))
                    # a short summary, not the book's own paragraph
                    self.assertLessEqual(len(note["en"]), 320, (name, key))
        self.assertIn("vultures", both("Ketoprofen")["contraindications"]["en"])
        self.assertIn("chelonians", both("Ivermectin")["contraindications"]["en"])
        self.assertIn("NSAIDs", both("Dexamethasone")["interactions"]["en"])
        self.assertIsNone(both("Acetazolamide")["interactions"])

    def test_dangers_printed_above_the_doses_are_shown(self):
        def warned(drug):
            return " ".join(w["en"] for w in EXOTIC.drugs[drug]["warnings"])

        self.assertIn("mortality", warned("Fenbendazole"))
        self.assertIn("ventilation", warned("Alfentanil"))
        self.assertIn("Never give IV", warned("Bupivacaine"))
        self.assertIn("corticosteroids", warned("Meloxicam"))
        self.assertIn("furosemide", warned("Gentamicin"))
        self.assertIn("rabbits", warned("Dexamethasone"))
        pigeon = self.doses("Fenbendazole", "Pigeons")[1]
        self.assertIn("mortality", pigeon["note"])
        self.assertEqual(pigeon["tag"], "warning")
        for name, drug in EXOTIC.drugs.items():
            self.assertTrue(all(w["fa"] and w["en"] for w in drug["warnings"]), name)

    def test_safety_warnings_are_served_in_both_languages(self):
        data = self.client.get("/api/exotic/drug/Fipronil").get_json()
        warning = data["species"][0]["warnings"][0]
        self.assertIn("rabbits", warning["en"])
        self.assertTrue(warning["fa"])

    def test_index_and_unknown_drug(self):
        index = self.client.get("/api/exotic/drugs").get_json()
        self.assertGreater(len(index), 300)
        self.assertEqual(self.client.get("/api/exotic/drug/Nothing").status_code, 404)

    def test_references_stay_apart(self):
        self.assertEqual(self.client.get("/api/drug/Tetracosactide (Tetracosactrin, ACTH)").status_code, 404)

    def test_home_offers_both_references(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn('href="#plumbs"', html)
        self.assertIn('href="#exotics"', html)


if __name__ == "__main__":
    unittest.main()
