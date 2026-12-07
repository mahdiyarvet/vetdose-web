"""
Load the book doses (one row per dose and dosing interval) from data/default_doses.csv
(mg/kg) and data/other_doses.csv (per animal, per m2, constant rate infusion).

Only rows a veterinarian approved (column "approved" = yes / بله) are served;
include_drafts=True (local review only) also returns the rest, marked unapproved.
The CSV is edited by hand in Excel, so bad rows are skipped, not trusted.
"""

import csv
import io
import math
import os

APPROVED = {"yes", "y", "ok", "1", "true", "بله", "بلی", "تایید", "تأیید"}
REJECTED = {"no", "n", "0", "false", "خیر", "نه", "رد"}   # never served, not even as a draft
UNITS = {"mg": "mg", "g": "g", "µg": "µg", "μg": "µg", "mcg": "µg", "ng": "ng",
         "%": "%", "pump": "pump", "packet": "packet", "drop": "drop", "drops": "drop", "inch": "inch", "puff": "puff", "tablet": "tablet", "patch": "patch",
         "implant": "implant", "teaspoon": "teaspoon", "syringe": "syringe", "iu": "IU", "units": "IU", "unit": "IU", "u": "IU", "mu": "mU", "ml": "ml", "meq": "mEq"}
BASES = {"kg", "animal", "m2", "cm3"}   # cm3 = per cm³ of tumour (the vet types the volume)
BSA_SPECIES = {"DOGS", "CATS"}   # the only surface-area formulas in static/calc.js


def _read_text(path):
    with open(path, "rb") as f:
        raw = f.read()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1256")   # Excel "CSV" on a Persian Windows


def load_default_doses(path, drugs, include_drafts=False):
    """Return {(drug, species): [dose, ...]} for well-formed rows."""
    out = {}
    if not os.path.exists(path):
        return out
    text = _read_text(path)
    header = text.split("\n", 1)[0]
    delimiter = max(",;\t", key=header.count)
    for line, row in enumerate(csv.DictReader(io.StringIO(text), delimiter=delimiter), start=2):
        row = {(k or "").strip(): (v or "").strip() for k, v in row.items() if k}
        approved = row.get("approved", "").lower() in APPROVED
        rejected = row.get("approved", "").lower() in REJECTED
        if rejected or not (approved or include_drafts):
            continue
        try:
            key = (row["drug"], row["species"].upper())
            low = float(row["dose_low"])
            high = float(row["dose_high"] or low)
            unit = UNITS[row["unit"].lower()]
            if key[1] not in drugs[key[0]]["species"]:
                raise ValueError("unknown species for this drug")
            if not (math.isfinite(high) and 0 < low <= high):
                raise ValueError("bad range")
            # empty basis = per kg, as in default_doses.csv
            basis = row.get("basis", "").lower() or "kg"
            rate = row.get("rate", "").lower()
            if basis not in BASES or rate not in ("", "min", "hour"):
                raise ValueError("unknown basis or rate")
            if rate and basis not in ("kg", "animal") or bool(rate) != (row.get("frequency") == "cri"):
                raise ValueError("a rate must be per kg or per animal with frequency cri")
            if basis == "m2" and key[1] not in BSA_SPECIES:
                raise ValueError("no surface-area formula for this species")
        except (KeyError, ValueError) as error:
            print(f"{os.path.basename(path)} line {line} skipped: {error!r}")
            continue
        out.setdefault(key, []).append({
            "low": low, "high": high, "unit": unit, "basis": basis, "rate": rate,
            "route": row.get("route", ""),
            "frequency": row.get("frequency", ""),
            "note": row.get("note", ""),
            "label": row.get("label", "").lower() in APPROVED,
            "tag": row.get("tag", ""),
            "source": row.get("source_text", ""),
            "approved": approved,
        })
    return out
