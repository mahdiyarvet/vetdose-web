"""
Second reference: exotic pets (BSAVA Small Animal Formulary Part B, 10th edition).

data/exotic.json holds structured dose facts only (no book text), keyed by drug,
and is served in the same shape as the Plumb's drugs so one calculator reads both.
"""

import json

UNITS = {"mg", "g", "µg", "ng", "IU", "ml", "mmol", "%", "drop", "implant", "capsule"}
# litre / ml / food: per litre of water, per ml of solution, per kg of food (the vet types the amount);
# bsa: per m², typed by the vet (the book gives no surface-area formula for these species);
# prep: a preparation figure such as an inspired gas percentage, shown but not calculated
BASES = {"kg", "animal", "bsa", "litre", "ml", "food", "prep"}


class Reference:
    def __init__(self, path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        self.groups = data["groups"]
        self.species = data["species"]
        self.drugs = data["drugs"]
        self.index = [{
            "name": name,
            "drug_class": drug["aka"],
            "aka": drug["aka"],
            "species": [s["key"] for s in drug["species"]],
            "has_dose": any(s["doses"] for s in drug["species"]),
        } for name, drug in self.drugs.items()]

    def drug(self, name):
        """One drug for the calculator, or None."""
        drug = self.drugs.get(name)
        if drug is None:
            return None
        species = []
        for entry in drug["species"]:
            meta = self.species[entry["key"]]
            species.append({
                "key": entry["key"],
                "label_fa": meta["fa"],
                "label_en": entry["key"],
                "emoji": meta["emoji"],
                "group": meta["group"],
                "group_fa": self.groups[meta["group"]],
                "text": "",
                "book_doses": [dict(d, label=False, source="", approved=True) for d in entry["doses"]],
                "warnings": drug["warnings"],
                "info": drug["info"] + entry["info"],
            })
        return {
            "name": name,
            "drug_class": drug["aka"],
            "page": drug["page"],
            "data_notice": None,
            "general_note": "",
            "species": species,
            "contraindications": drug["contraindications"],
            "interactions": drug["interactions"],
            "adverse": None,
            "precautions": None,
        }
