"""
Run with:  python -m unittest -v
"""

import unittest

from export_dose_review import DOSE_CHECKS, DRUGS
from dose_safety import build_vocabulary, check_dose

VOCAB = build_vocabulary(["Dobutamine", "Butorphanol", "Diazepam"])


def check(text, low, high=None, unit="mg", species="DOGS", drug="Dobutamine"):
    dose = {"low": low, "high": low if high is None else high, "unit": unit}
    return check_dose(species, text, dose, drug, VOCAB)


class CheckDoseTests(unittest.TestCase):
    def assertBlocked(self, result, reason):
        self.assertFalse(result["safe"], result)
        self.assertIn(reason, result["reasons"])

    def test_plain_per_kg_dose_is_allowed(self):
        self.assertTrue(check("DOGS: Give 2 – 4 mg/kg IV.", 2, 4)["safe"])
        self.assertTrue(check("DOGS: Give 5 mg/\nkg PO every 12 hours.", 5)["safe"])

    def test_rate_doses_are_blocked(self):
        for tail in ("/minute IV CRI", "/min", "/hour", "/hr", "/day", " per day"):
            self.assertBlocked(check(f"DOGS: 2 – 15 µg/kg{tail}.", 2, 15, "µg"), "rate")

    def test_metabolic_weight(self):
        self.assertBlocked(check("DOGS: 140 mg/kg0.75 PO", 140), "metabolic_weight")

    def test_other_species_is_hidden(self):
        text = "CATS: 0.2 mg/kg IV.\nHORSES (EQUIDS): 17.8 µg/kg IV."
        result = check(text, 17.8, unit="µg", species="CATS")
        self.assertTrue(result["hidden"])
        self.assertFalse(result["safe"])

    def test_combined_header_belongs_to_both(self):
        text = "DOGS/CATS: 3 mg/kg PO."
        self.assertTrue(check(text, 3, species="DOGS")["safe"])
        self.assertTrue(check(text, 3, species="CATS")["safe"])

    def test_note_header_does_not_end_the_section(self):
        self.assertTrue(check("DOGS:\nNOTE: 3 mg/kg PO.", 3)["safe"])

    def test_other_drug_in_combination(self):
        text = "CATS: Give diazepam 0.03 mg/kg IV."
        self.assertBlocked(check(text, 0.03, species="CATS", drug="Butorphanol"), "other_drug")
        self.assertTrue(check(text, 0.03, species="CATS", drug="Diazepam")["safe"])

    def test_one_end_of_a_range(self):
        self.assertBlocked(check("DOGS: 5 – 10 mg/kg PO", 10), "partial_range")

    def test_cumulative_and_inverted_and_missing(self):
        self.assertBlocked(check("DOGS: cumulative doses of 12 mg/kg", 12), "cumulative")
        self.assertBlocked(check("DOGS: 0.005 – 0.001 mg/kg", 0.005, 0.001), "bad_range")
        self.assertBlocked(check("DOGS: no numbers here", 7), "unverified")

    def test_cumulative_from_previous_sentence(self):
        text = ("DOGS: Cumulative dose recommendations vary and depend on response; "
                "most recommendations range from 9 – 12 mg/kg.")
        self.assertBlocked(check(text, 9, 12), "cumulative")

    def test_route_must_match_the_text(self):
        dose = {"low": 2, "high": 2, "unit": "mg", "route": "IM"}
        self.assertBlocked(check_dose("DOGS", "DOGS: 2 mg/kg IV.", dose), "route_mismatch")
        self.assertTrue(check_dose("DOGS", "DOGS: 2 mg/kg IV, IM, or SC.", dose)["safe"])

    def test_route_after_a_unit_conversion(self):
        text = "DOGS: 0.002 mg/kg (2 µg/kg) IV."
        dose = {"low": 0.002, "high": 0.002, "unit": "mg", "route": "IM"}
        self.assertBlocked(check_dose("DOGS", text, dose), "route_mismatch")

    def test_known_dangerous_entries_stay_blocked(self):
        for name, sp, low, high in [("Amphotericin B", "DOGS", 9, 12),
                                    ("Amphotericin B", "DOGS", 8, 26),
                                    ("Fatty Acids, Omega-3", "DOGS", 140, 140),
                                    ("Glycopyrrolate", "HORSES", 0.005, 0.001)]:
            found = [c for d, c in zip(DRUGS[name]["species"][sp]["doses"], DOSE_CHECKS[(name, sp)])
                     if (d["low"], d["high"]) == (low, high)]
            self.assertTrue(found, (name, sp, low))
            self.assertFalse(any(c["safe"] for c in found), (name, sp, low))

    def test_diluent_volume(self):
        text = "DOGS: dilute to a total volume of 0.2 mL/kg."
        self.assertBlocked(check(text, 0.2, unit="ml"), "diluent_volume")

    def test_converted_dose_of_another_drug(self):
        text = "CATS: diazepam 600 µg/m2 (≈30 µg/kg) was given."
        self.assertBlocked(check(text, 30, unit="µg", species="CATS", drug="Butorphanol"), "other_drug")

    def test_ambiguous_number_is_blocked(self):
        text = "DOGS: 2 mg/kg IV bolus, then 2 mg/kg/hour."
        self.assertBlocked(check(text, 2), "rate")


if __name__ == "__main__":
    unittest.main()
