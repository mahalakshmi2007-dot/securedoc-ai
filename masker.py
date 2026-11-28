"""
SecureDoc AI - masking rules.

    Mobile   9876543210          -> XXXXXXX210        (prefix such as +91 kept)
    Email    example@gmail.com   -> e******@gmail.com
    Aadhaar  123456789012        -> XXXX XXXX 9012
    PAN      ABCDE1234F          -> XXXXX1234X
    PIN      600028              -> 60XXXX            (only broad region kept)
    DOB      15/08/1990          -> XX/XX/XXXX        (fully masked, layout kept)
"""
import re


def mask_mobile(value):
    digits = re.sub(r"\D", "", value)
    number = digits[-10:]
    masked = "X" * 7 + number[-3:]
    # keep a country/trunk prefix if the original had one
    m = re.match(r"^\s*(\+91|0091|91|0)[ -]?(?=[6-9])", value)
    if m and len(digits) > 10:
        prefix = m.group(1)
        return f"0{masked}" if prefix == "0" else f"{prefix} {masked}"
    return masked


def mask_email(value):
    local, _, domain = value.partition("@")
    if not local:
        return value
    return local[0] + "*" * max(len(local) - 1, 1) + "@" + domain


def mask_aadhaar(value):
    digits = re.sub(r"\D", "", value)
    return f"XXXX XXXX {digits[-4:]}"


def mask_pan(value):
    v = value.upper()
    return "XXXXX" + v[5:9] + "X"


def mask_pin(value):
    digits = re.sub(r"\D", "", value)
    return digits[:2] + "XXXX"


def mask_dob(value):
    # Replace every digit and every letter with X, keep separators/spaces.
    return re.sub(r"[A-Za-z0-9]", "X", value)


MASKERS = {
    "MOBILE": mask_mobile,
    "EMAIL": mask_email,
    "AADHAAR": mask_aadhaar,
    "PAN": mask_pan,
    "PIN": mask_pin,
    "DOB": mask_dob,
}


def mask_value(category, value):
    return MASKERS[category](value)


def mask_text(text, detections):
    """Return (masked_text, detections_with_masked_value).

    Spans are replaced from the end of the text to the start so earlier
    offsets stay correct. The input text is never modified in place.
    """
    out = text
    enriched = []
    for d in sorted(detections, key=lambda x: x["start"], reverse=True):
        masked = mask_value(d["category"], d["value"])
        out = out[:d["start"]] + masked + out[d["end"]:]
        enriched.append({**d, "masked_value": masked})
    enriched.sort(key=lambda x: x["start"])
    return out, enriched
