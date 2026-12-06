"""
Fail-closed safety check for the auto-extracted doses in data/drugs.json.

Each numeric dose is looked up again in the book text it came from.
A dose is calculable only if every place it appears (in the right species
section) is a plain per-kg dose. Anything else is blocked, including doses
that cannot be found in the text at all.

This is a text heuristic. Passing it does NOT mean a dose was verified by a
veterinarian.
"""

import re

# ---------------------------------------------------------------------------
# Species sections inside the raw text
# ---------------------------------------------------------------------------
HEADER_RE = re.compile(
    r"(?m)^[ \t]*([A-Z][A-Z0-9/,&.'’ \-]*(?:\n[A-Z][A-Z/,& \-]*)?"
    r"(?:[ \t]*\([^)\n]*\))?)[ \t]*:"
)

ANIMAL_WORDS = re.compile(
    r"\b(DOGS?|CATS?|HORSES?|EQUINE|EQUIDS?|FOALS?|DONKEYS?|CATTLE|COWS?|CALVES|BOVINE|"
    r"RUMINANTS?|SWINE|PIGS?|SHEEP|LAMBS?|GOATS?|CAMELIDS?|LLAMAS?|ALPACAS?|RABBITS?|"
    r"RODENTS?|MAMMALS?|HEDGEHOGS?|MICE|RATS?|FERRETS?|MINK|BIRDS?|AVIAN|POULTRY|"
    r"CHICKENS?|TURKEYS?|REPTILES?|TURTLES?|TORTOISES?|AMPHIBIANS?|FISH|BEARS?|DEER|"
    r"ELK|REINDEER|BEES?|ANIMALS?)\b"
)

# A header belongs to a species if it names one of these words.
OWN_WORDS = {
    "DOGS": r"DOGS?",
    "CATS": r"CATS?",
    "HORSES": r"HORSES?|EQUINE|EQUIDS?|FOALS?|LARGE ANIMALS",
    "CATTLE": r"CATTLE|COWS?|CALVES|BOVINE|(?<!SMALL )RUMINANTS?|FOOD ANIMALS|LARGE ANIMALS",
    "SHEEP": r"SHEEP|LAMBS?|RUMINANTS?|FOOD ANIMALS",
    "GOATS": r"GOATS?|RUMINANTS?|FOOD ANIMALS",
    "SWINE": r"SWINE|(?<!GUINEA )PIGS?|FOOD ANIMALS",
    "RABBITS": r"RABBITS?",
    "SMALL MAMMALS": r"SMALL MAMMALS?|RODENTS?|GUINEA PIGS?|HEDGEHOGS?|MICE|RATS?",
    "FERRETS": r"FERRETS?",
    "BIRDS": r"BIRDS?|AVIAN|POULTRY|CHICKENS?|TURKEYS?",
    "REPTILES": r"REPTILES?|TURTLES?|TORTOISES?",
}


def section_spans(species, text):
    """Return [(start, end, belongs_to_species)] covering the whole text."""
    marks = [(0, True)]
    for m in HEADER_RE.finditer(text):
        header = " ".join(m.group(1).split())
        header = re.sub(r"\(.*?\)", " ", header) if "CAMELIDS" in header else header
        if not ANIMAL_WORDS.search(header):
            continue  # NOTE:, WARNING:, CRI: ... keep the current section
        if header.startswith("BIG CATS"):
            own = False
        else:
            own = bool(re.search(r"\b(?:%s)\b" % OWN_WORDS.get(species, species), header))
        marks.append((m.start(), own))
    ends = [start for start, _ in marks[1:]] + [len(text)]
    return [(start, end, own) for (start, own), end in zip(marks, ends)]


# ---------------------------------------------------------------------------
# Finding a dose in the text
# ---------------------------------------------------------------------------
UNIT_PATTERNS = {
    "mg": r"mg",
    "g": r"(?:g|gm|grams?)",
    "µg": r"(?:µg|μg|mcg|micrograms?)",
    "ml": r"m[lL]",
    "units": r"(?:units?|IU|U)",
}
UNIT_ALIASES = {"μg": "µg", "mcg": "µg", "unit": "units"}

DASH = r"(?:–|—|‒|−|-|to\b)"
PER_KG = r"\s*/\s*kg"


def _number(value):
    text = ("%f" % value).rstrip("0").rstrip(".")
    if "." in text:
        whole, frac = text.split(".")
        whole = r"0?" if whole == "0" else whole
        return whole + r"\." + frac + r"0*"
    if len(text) > 3:
        text = text[:-3] + ",?" + text[-3:]
    return text + r"(?:\.0+)?"


def _dose_regex(low, high, unit):
    u = UNIT_PATTERNS.get(UNIT_ALIASES.get(unit, unit), re.escape(unit))
    num = _number(low)
    if low != high:
        num += r"(?:\s*%s(?:%s)?)?\s*%s\s*%s" % (u, PER_KG, DASH, _number(high))
    return re.compile(r"(?<![\d.])(?<!\d,)" + num + r"\s*" + u + r"(?![A-Za-z])")


TIME = r"(?:minutes?|min|hours?|hrs?|h|days?|d|24\s*h(?:ou)?rs?)(?![A-Za-z])"


# Poisoning *treatments* are legitimate doses, so only block toxic-dose wording.
TOXIC_DOSE = (r"toxic dose|toxic at|(?:is|are|was|were) toxic|\blethal|\bLD50\b|overdose of|"
              r"toxicity (?:was|were|has|have|may|can|occurr?|seen|noted|reported|at\b)")


# ---------------------------------------------------------------------------
# Combination protocols: "diazepam 0.03 mg/kg" listed under another drug
# ---------------------------------------------------------------------------
GENERIC_WORDS = {
    "acetate", "acid", "activated", "alpha", "anesthetic", "calcium", "chloride",
    "citrate", "combination", "crystalline", "dextrose", "fatty", "human", "injection",
    "intravenous", "iodide", "liposome", "local", "magnesium", "ophthalmic", "oxide",
    "potassium", "products", "regular", "sodium", "solutions", "succinate", "sulfate",
    "systemic", "topical", "transdermal", "water",
}
# Often co-administered but not (or differently) named in the database.
EXTRA_DRUGS = {
    "medetomidine", "lidocaine", "ketamine", "midazolam", "diazepam", "xylazine",
    "romifidine", "thiopental", "tiletamine", "zolazepam", "guaifenesin", "propofol",
    "acetaminophen", "alfaprostol", "atovaquone", "azathioprine", "butylscopolamine",
    "cycloserine", "dimenhydrinate", "emodepside", "enalapril", "filgrastim",
    "hydroxocobalamin", "mefenoxam", "moxidectin", "niacinamide", "pyrazinamide",
    "rifabutin", "sucralfate", "sulfamethoxazole", "tolazoline",
}


def name_words(name):
    return {w for w in re.findall(r"[a-z]{5,}", name.lower()) if w not in GENERIC_WORDS}


def build_vocabulary(names):
    words = set(EXTRA_DRUGS)
    for name in names:
        words |= name_words(name)
    return words


def _other_drug(text, match, own_words, vocabulary):
    """True if the number is written next to a different drug's name."""
    before = re.sub(r"\s+", " ", text[max(0, match.start() - 90):match.start()]).lower()
    before = re.sub(r"[\d.,]+(?: ?[–-] ?[\d.,]+)? ?(?:mg|g|µg|μg|mcg|ml|units?) ?/ ?(?:kg|m2|m²) ?\(≈? ?$",
                    "", before)
    found = list(re.finditer(r"[a-z]{5,}", before))
    for word in reversed(found):
        if word.group() in vocabulary:
            gap = before[word.end():]
            if len(gap) <= 20 and not re.search(r"[\d.;,+±:/]", gap):
                if word.group() not in own_words:
                    return True
            break
    after = re.sub(r"\s+", " ", text[match.end():match.end() + 60]).lower()
    m = re.match(r" ?/ ?kg(?: (?:iv|im|sc|po))?(?: of)? ([a-z]{5,})", after)
    return bool(m and m.group(1) in vocabulary and m.group(1) not in own_words)


ROUTE = r"(?:IV|IM|SC|SQ|PO|IO|IP)\b"
ROUTE_LIST = r"(?:\s*\([^()]*\)|\))?\s*(%s(?:(?:\s*,\s*(?:or\s+|and\s+)?|\s+or\s+|\s+and\s+|/)%s)*)" % (ROUTE, ROUTE)


def _issue_at(text, match, single_value, route=None):
    """Return the reason this occurrence is not a plain per-kg dose, or None."""
    before = re.sub(r"\s+", " ", text[max(0, match.start() - 120):match.start()])
    sentence = re.split(r"(?<=[a-z)\]])\.(?:[\d,–\-]*)\s|;\s", before)[-1]
    after = text[match.end():match.end() + 90]

    kg = re.match(PER_KG + r"(?![A-Za-z])", after)
    if not kg:
        return "not_per_kg"
    tail = re.sub(r"\s+", " ", after[kg.end():])

    if re.match(r"\s?\^?0\.\d", tail):
        return "metabolic_weight"
    if re.match(r"[\d,–\-]{0,8}\s?(?:/|per\b|an?\b)\s?" + TIME, tail, re.I):
        return "rate"
    next_part = re.split(r"\.\s", tail)[0][:60]
    if re.search(r"\bdivided\b", next_part, re.I) or re.search(r"total daily|daily dose of", sentence, re.I):
        return "divided"
    # "Cumulative dose recommendations vary ... range from 9 - 12 mg/kg" spans sentences
    wide = re.sub(r"\s+", " ", text[max(0, match.start() - 220):match.start()])
    if (re.search(r"cumulative", wide, re.I)
            or re.search(r"total dose", sentence, re.I)
            or re.match(r"[^.;()]{0,20}(?:cumulative|total dose)", tail, re.I)):
        return "cumulative"
    if re.search(TOXIC_DOSE, sentence, re.I):
        return "toxic_context"
    if re.search(r"(?:not (?:to )?exceed(?:ing)?|maximum(?: dose)?(?: of)?|max\.?)\s*:?\s*$", sentence, re.I):
        return "ceiling"
    if single_value and re.search(r"\d\s*(?:(?:mg|g|µg|μg|mcg|mL|units?)(?:/kg)?\s*)?%s\s*$" % DASH, before):
        return "partial_range"
    if UNIT_PATTERNS["ml"] in match.re.pattern and re.search(r"volume(?: of)?\s*$", sentence, re.I):
        return "diluent_volume"
    stated = re.match(ROUTE_LIST, tail)
    if route in ("IV", "IM", "SC", "PO", "IO", "IP", "Epidural") and stated:
        routes = {r.replace("SQ", "SC") for r in re.findall(ROUTE, stated.group(1))}
        if route not in routes:
            return "route_mismatch"
    return None


def _excerpt(text, match):
    """The surrounding book text, with the matched dose marked \u27e6like this\u27e7."""
    start = max(0, match.start() - 110)
    end = min(len(text), match.end() + 70)
    snippet = (text[start:match.start()] + "\u27e6" + match.group() + "\u27e7"
               + text[match.end():end])
    snippet = re.sub(r"\s+", " ", snippet).strip()
    return ("\u2026 " if start else "") + snippet + (" \u2026" if end < len(text) else "")


def check_dose(species, text, dose, drug_name="", vocabulary=frozenset()):
    """
    Return {"safe": bool, "reasons": [code], "excerpt": str, "hidden": bool}.

    hidden=True means the number only appears under another species, so it
    should not be offered for this one at all.
    """
    low, high = dose["low"], dose["high"]
    if low > high or low <= 0:
        return {"safe": False, "reasons": ["bad_range"], "excerpt": "", "hidden": False}

    matches = list(_dose_regex(low, high, dose["unit"]).finditer(text))
    if not matches:
        return {"safe": False, "reasons": ["unverified"], "excerpt": "", "hidden": False}

    spans = section_spans(species, text)
    own = [m for m in matches
           if any(a <= m.start() < b and mine for a, b, mine in spans)]
    if not own:
        return {"safe": False, "reasons": ["other_species"],
                "excerpt": _excerpt(text, matches[0]), "hidden": True}

    own_words = name_words(drug_name)
    issues = ["other_drug" if _other_drug(text, m, own_words, vocabulary)
              else _issue_at(text, m, low == high, dose.get("route")) for m in own]
    reasons = sorted({i for i in issues if i})
    # "10 mg" next to "10 mg/kg" is usually unrelated; only block on it alone.
    if "not_per_kg" in reasons and any(i != "not_per_kg" for i in issues):
        reasons.remove("not_per_kg")
    first_bad = next((m for m, i in zip(own, issues) if i in reasons), own[0])
    return {"safe": not reasons, "reasons": reasons,
            "excerpt": _excerpt(text, first_bad), "hidden": False}
