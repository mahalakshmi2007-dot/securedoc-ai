"""
SecureDoc AI - PII detection engine (rule-based MVP).

Detection uses Python regular expressions plus simple rule-based NLP
(keyword context windows and format checks). It is NOT a machine-learning
model.

IMPORTANT: a match only means the text has the *format* of an identifier.
It does not prove that the number belongs to a real person or that it was
officially issued. The `confidence` value reflects format checks only.

Categories:
    MOBILE   - Indian mobile numbers (10 digits starting 6-9, optional +91/0)
    EMAIL    - e-mail addresses
    AADHAAR  - Aadhaar-like 12-digit numbers (Verhoeff check raises confidence)
    PAN      - PAN-like identifiers (5 letters, 4 digits, 1 letter)
    PIN      - Indian PIN codes (6 digits, only when address context is present)
    DOB      - dates of birth (a valid date with birth-related context)
"""
import re
from datetime import date, datetime

import pandas as pd

CATEGORIES = ["MOBILE", "EMAIL", "AADHAAR", "PAN", "PIN", "DOB"]

CATEGORY_LABELS = {
    "MOBILE": "Mobile Number",
    "EMAIL": "Email Address",
    "AADHAAR": "Aadhaar-like Number",
    "PAN": "PAN-like Identifier",
    "PIN": "PIN Code",
    "DOB": "Date of Birth",
}

# Lower number = higher priority when two matches overlap.
PRIORITY = {"EMAIL": 0, "PAN": 1, "DOB": 2, "AADHAAR": 3, "MOBILE": 4, "PIN": 5}

# ---------------------------------------------------------------- patterns
EMAIL_RE = re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b")

# PAN format: AAAAA9999A. Real PANs use a restricted 4th character
# (entity type); we accept any letter but give higher confidence when it fits.
PAN_RE = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
PAN_ENTITY_CHARS = set("ABCFGHLJPTK")

# 12 digits, optionally grouped 4-4-4 with the SAME separator (space or hyphen).
AADHAAR_RE = re.compile(r"(?<![\d])(\d{4})([ -]?)(\d{4})\2(\d{4})(?![\d])")

# Optional prefix (+91 / 91 / 0091 / 0), then 10 digits starting 6-9,
# optionally split 5-5 by a space or hyphen.
MOBILE_RE = re.compile(
    r"(?<![\d+])(?P<prefix>(?:\+91|0091|91)[ -]?|0)?(?P<num>[6-9]\d{4}[ -]?\d{5})(?![\d])"
)

PIN_RE = re.compile(r"(?<![\d])([1-9]\d{2}) ?(\d{3})(?![\d])")
PIN_KEYWORDS = re.compile(r"\b(pin|pincode|pin code|postal|post code|postcode|zip|address)\b", re.I)
# "Chennai - 600028", "Coimbatore, 641001", "Madurai-625001"
PIN_CITY_CONTEXT = re.compile(r"[A-Z][a-zA-Z]+\s*[-,–]\s*$")

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
_MON = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"

# Supported DOB formats (each tuple: regex, parser)
DATE_PATTERNS = [
    # 15/08/1990, 15-08-1990, 15.08.1990
    (re.compile(r"(?<![\d])(\d{1,2})([/.-])(\d{1,2})\2(\d{4})(?![\d])"),
     lambda m: (int(m.group(4)), int(m.group(3)), int(m.group(1)))),
    # 1990-08-15
    (re.compile(r"(?<![\d])(\d{4})-(\d{1,2})-(\d{1,2})(?![\d])"),
     lambda m: (int(m.group(1)), int(m.group(2)), int(m.group(3)))),
    # 15 August 1990, 15-Aug-1990, 15 Aug, 1990
    (re.compile(r"(?<![\d])(\d{1,2})(?:st|nd|rd|th)?[ -](" + _MON + r")\.?[ ,-]+(\d{4})(?![\d])", re.I),
     lambda m: (int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))),
    # August 15, 1990
    (re.compile(r"\b(" + _MON + r")\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})(?![\d])", re.I),
     lambda m: (int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2)))),
]
DOB_KEYWORDS = re.compile(r"\b(d\.?\s?o\.?\s?b\.?|date of birth|birth ?date|born( on)?|birthday)\b", re.I)

CONTEXT_WINDOW = 40  # characters of text inspected before a candidate


# ---------------------------------------------------------------- helpers
_VERHOEFF_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
    [2, 3, 4, 0, 1, 7, 8, 9, 5, 6], [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
    [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
    [8, 7, 6, 5, 9, 3, 2, 1, 0, 4], [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
_VERHOEFF_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
    [5, 8, 0, 3, 7, 9, 6, 1, 4, 2], [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
    [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]


def verhoeff_valid(number: str) -> bool:
    """Verhoeff checksum (the check-digit scheme used by Aadhaar numbers).
    Passing it only means the digits are internally consistent."""
    c = 0
    for i, ch in enumerate(reversed(number)):
        c = _VERHOEFF_D[c][_VERHOEFF_P[i % 8][int(ch)]]
    return c == 0


def _context_before(text, start, window=CONTEXT_WINDOW):
    """Text immediately before `start`, limited to the same line."""
    chunk = text[max(0, start - window):start]
    return chunk.split("\n")[-1]


def _valid_birth_date(y, m, d):
    try:
        dt = date(y, m, d)
    except ValueError:
        return False
    return 1900 <= y and dt <= datetime.now().date()


# ---------------------------------------------------------------- finders
def _find_emails(text):
    for m in EMAIL_RE.finditer(text):
        yield dict(category="EMAIL", start=m.start(), end=m.end(), confidence="high")


def _find_pans(text):
    for m in PAN_RE.finditer(text):
        conf = "high" if m.group(0)[3] in PAN_ENTITY_CHARS else "medium"
        yield dict(category="PAN", start=m.start(), end=m.end(), confidence=conf)


def _find_aadhaar(text):
    for m in AADHAAR_RE.finditer(text):
        digits = m.group(1) + m.group(3) + m.group(4)
        # Real Aadhaar numbers do not start with 0 or 1.
        if digits[0] in "01":
            conf = "low"
        elif verhoeff_valid(digits):
            conf = "high"
        else:
            conf = "medium"
        yield dict(category="AADHAAR", start=m.start(), end=m.end(), confidence=conf)


def _find_mobiles(text):
    for m in MOBILE_RE.finditer(text):
        conf = "high" if m.group("prefix") else "medium"
        yield dict(category="MOBILE", start=m.start(), end=m.end(), confidence=conf)


def _find_pins(text):
    for m in PIN_RE.finditer(text):
        before = _context_before(text, m.start())
        if PIN_KEYWORDS.search(before):
            conf = "high"
        elif PIN_CITY_CONTEXT.search(before):
            conf = "medium"
        else:
            continue  # a bare 6-digit number is too ambiguous (amounts, refs...)
        yield dict(category="PIN", start=m.start(), end=m.end(), confidence=conf)


def _find_dobs(text):
    for regex, parse in DATE_PATTERNS:
        for m in regex.finditer(text):
            try:
                y, mo, d = parse(m)
            except (KeyError, ValueError):
                continue
            if not _valid_birth_date(y, mo, d):
                continue
            # Rule: only dates with birth-related context are DOBs
            # (issue dates, deadlines etc. are not personal data by themselves).
            # The keyword must be close (<= 25 chars) and no other number may
            # sit between the keyword and the date.
            before = _context_before(text, m.start(), 60)
            kws = list(DOB_KEYWORDS.finditer(before))
            if not kws:
                continue
            gap = before[kws[-1].end():]
            if len(gap) > 25 or re.search(r"\d", gap):
                continue
            yield dict(category="DOB", start=m.start(), end=m.end(), confidence="high")


FINDERS = [_find_emails, _find_pans, _find_dobs, _find_aadhaar, _find_mobiles, _find_pins]


def _resolve_overlaps(matches):
    """Keep the highest-priority match whenever spans overlap."""
    ordered = sorted(matches, key=lambda x: (PRIORITY[x["category"]], x["start"]))
    kept = []
    for cand in ordered:
        if all(cand["end"] <= k["start"] or cand["start"] >= k["end"] for k in kept):
            kept.append(cand)
    return sorted(kept, key=lambda x: x["start"])


def detect_pii(text):
    """Return a list of detections sorted by position.

    Each detection: {category, label, start, end, value, confidence}
    `value` is the matched text; callers must never log or store it.
    """
    if not text:
        return []
    found = []
    for finder in FINDERS:
        found.extend(finder(text))
    results = _resolve_overlaps(found)
    for r in results:
        r["value"] = text[r["start"]:r["end"]]
        r["label"] = CATEGORY_LABELS[r["category"]]
    return results


def summarize(detections):
    """Category-wise counts (uses Pandas). Always includes every category."""
    counts = {c: 0 for c in CATEGORIES}
    if detections:
        df = pd.DataFrame(detections, columns=["category"]) if isinstance(detections[0], str) \
            else pd.DataFrame(detections)[["category"]]
        for cat, n in df["category"].value_counts().items():
            counts[cat] = int(n)
    return {"total": int(sum(counts.values())), "by_category": counts}
