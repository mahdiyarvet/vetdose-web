"""
Write review/dose_review.csv: every blocked or hidden dose, for a veterinarian
to compare with Plumb's. Opens in Excel.

    python export_dose_review.py
"""

import csv
import os

from app import BASE_DIR, DRUGS
from dose_safety import build_vocabulary, check_dose

VOCABULARY = build_vocabulary(DRUGS)
DOSE_CHECKS = {
    (name, sp): [check_dose(sp, sd["text"], dose, name, VOCABULARY) for dose in sd["doses"]]
    for name, d in DRUGS.items()
    for sp, sd in d.get("species", {}).items()
}

OUT = os.path.join(BASE_DIR, "review", "dose_review.csv")

COLUMNS = ["drug", "species", "dose_id", "route", "low", "high", "unit",
           "hidden", "reasons", "source_text",
           "vet_decision", "vet_correct_dose", "vet_note"]


def has_vet_entries():
    if not os.path.exists(OUT):
        return False
    with open(OUT, encoding="utf-8-sig", newline="") as f:
        return any((row.get(c) or "").strip()
                   for row in csv.DictReader(f)
                   for c in ("vet_decision", "vet_correct_dose", "vet_note"))


def main():
    if has_vet_entries():
        raise SystemExit(f"{OUT} contains veterinary notes; rename it first.")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    rows = 0
    with open(OUT, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(COLUMNS)
        for (name, sp), checks in sorted(DOSE_CHECKS.items()):
            for i, (dose, check) in enumerate(zip(DRUGS[name]["species"][sp]["doses"], checks)):
                if check["safe"]:
                    continue
                writer.writerow([
                    name, sp, i, dose["route"], dose["low"], dose["high"], dose["unit"],
                    "yes" if check["hidden"] else "", " ".join(check["reasons"]),
                    check["excerpt"], "", "", "",
                ])
                rows += 1
    print(f"{rows} doses written to {OUT}")


if __name__ == "__main__":
    main()
