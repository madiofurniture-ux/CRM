"""GST details on quotations and sales orders (docs/GST_DETAILS.md).

Who the buyer is for GST, and where the supply goes, decide how the tax on a quotation or order splits:
CGST + SGST inside the company's home state, IGST across states, and IGST always for an SEZ unit or an export.

Built from the two CRMs staff know (docs/GST_DETAILS.md "Where this comes from"):
- Dynamics 365 (India GST): a GST customer type (Registered / Unregistered / Composition / SEZ / Export), the
  15-character GSTIN whose first two digits must be the registration state, and the state pair (company state vs.
  place of supply) choosing CGST + SGST or IGST.
- Salesforce (Revenue Cloud tax treatment): the customer record is the default, the quotation carries the tax
  details, and they travel to the order and on to the invoice instead of being typed again.

Pure helpers only: server.py reads the settings and customers and calls `shape`.
"""
from __future__ import annotations

import re
from typing import Any, Optional

# GST state codes (the first two digits of a GSTIN), as the GST portal and NIC e-way bill use them.
STATES: dict[str, str] = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand",
    "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim",
    "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura",
    "17": "Meghalaya", "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh",
    "23": "Madhya Pradesh", "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra",
    "29": "Karnataka", "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry",
    "35": "Andaman and Nicobar Islands", "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh",
    "97": "Other Territory", "96": "Other Country",
}
# Older codes still printed on registrations: Daman and Diu (merged into 26 in 2020), Andhra Pradesh before 2018.
_OLD_CODES = {"25": "26", "28": "37"}
_ALIASES = {"orissa": "Odisha", "pondicherry": "Puducherry", "j&k": "Jammu and Kashmir",
            "daman and diu": "Dadra and Nagar Haveli and Daman and Diu",
            "dadra and nagar haveli": "Dadra and Nagar Haveli and Daman and Diu",
            "andaman & nicobar islands": "Andaman and Nicobar Islands", "new delhi": "Delhi", "nct of delhi": "Delhi",
            "foreign": "Other Country", "outside india": "Other Country", "export": "Other Country"}
_BY_NAME = {v.lower(): v for v in STATES.values()}
STATE_CODE = {v: k for k, v in STATES.items()}

# Dynamics 365 / Business Central "GST Customer Type", kept to the ones a showroom meets.
GST_TYPES = ("Unregistered", "Registered", "Composition", "SEZ", "Export")
NEEDS_GSTIN = ("Registered", "Composition", "SEZ")
ALWAYS_IGST = ("SEZ", "Export")              # zero-rated / export supplies are invoiced with IGST
FIELDS = ("gst_type", "gstin", "gst_legal_name", "place_of_supply")

_GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


class GstError(ValueError):
    """A GST detail that can't be saved; the message is for the person who typed it."""


def clean_gstin(value: Any) -> str:
    return re.sub(r"[\s-]+", "", str(value or "")).upper()


def gstin_check_char(first14: str) -> str:
    """The 15th character of a GSTIN: the GSTN's mod-36 check over the first 14."""
    total = 0
    for i, ch in enumerate(first14):
        product = _CHARS.index(ch) * (2 if i % 2 else 1)
        total += product // 36 + product % 36
    return _CHARS[(36 - total % 36) % 36]


def gstin_problem(gstin: str) -> str:
    """'' when the GSTIN is well formed, else what is wrong with it, in plain words."""
    g = clean_gstin(gstin)
    if len(g) != 15:
        return f"A GSTIN has 15 characters; {g or 'this'} has {len(g)}."
    if not _GSTIN_RE.match(g):
        return (f"{g} isn't a GSTIN: it should read like 36ABCDE1234F1Z5 (state code, PAN, entity number, Z, "
                "check character).")
    if _OLD_CODES.get(g[:2], g[:2]) not in STATES:
        return f"{g} starts with {g[:2]}, which isn't a GST state code."
    if gstin_check_char(g[:14]) != g[14]:
        return f"{g} doesn't pass the GSTIN check: one of its characters is probably mistyped."
    return ""


def state_of_gstin(gstin: Any) -> str:
    g = clean_gstin(gstin)
    code = _OLD_CODES.get(g[:2], g[:2]) if len(g) >= 2 else ""
    return STATES.get(code, "")


def state_name(value: Any) -> str:
    """A state as staff may type or pick it ("36", "36-Telangana", "telangana", "Orissa") as the one name the CRM
    keeps; '' when blank. Raises GstError for a place that isn't an Indian state or union territory."""
    raw = str(value or "").strip()
    if not raw:
        return ""
    m = re.match(r"^(\d{1,2})\b", raw)
    if m:
        code = _OLD_CODES.get(m.group(1).zfill(2), m.group(1).zfill(2))
        if code in STATES:
            return STATES[code]
    text = re.sub(r"^\d{1,2}\s*[-–:.]?\s*", "", raw).strip().lower()
    text = re.sub(r"\s+", " ", text)
    if text in _BY_NAME:
        return _BY_NAME[text]
    if text in _ALIASES:
        return _ALIASES[text]
    raise GstError(f"{raw} isn't an Indian state or union territory. Pick the place of supply from the list.")


def gst_type(value: Any) -> str:
    raw = str(value or "").strip().lower()
    if not raw:
        return ""
    for t in GST_TYPES:
        if raw == t.lower():
            return t
    if raw in ("b2c", "consumer", "unregistered person"):
        return "Unregistered"
    if raw in ("b2b", "regular"):
        return "Registered"
    if raw in ("sez unit", "sez developer"):
        return "SEZ"
    raise GstError(f"GST type must be one of {', '.join(GST_TYPES)}.")


def interstate(place_of_supply: Any, home_state: Any, kind: Any = "") -> bool:
    """IGST (True) or CGST + SGST (False). An SEZ unit or an export is IGST wherever it is; otherwise a place of
    supply outside the home state is. No place of supply means the home state."""
    if str(kind or "") in ALWAYS_IGST:
        return True
    pos, home = str(place_of_supply or "").strip().lower(), str(home_state or "").strip().lower()
    return bool(pos and home and pos != home)


def split(tax_total: Any, is_igst: bool) -> dict:
    """The GST in a total as the invoice will show it: half CGST, half SGST, or all IGST."""
    try:
        tax = round(float(tax_total or 0), 2)
    except (TypeError, ValueError):
        tax = 0.0
    if is_igst:
        return {"cgst": 0.0, "sgst": 0.0, "igst": tax}
    cgst = round(tax / 2, 2)
    return {"cgst": cgst, "sgst": round(tax - cgst, 2), "igst": 0.0}


def touched(doc: dict) -> bool:
    return any(f in doc for f in FIELDS)


def shape(doc: dict, prev: Optional[dict], home_state: Any) -> None:
    """Check and complete the GST details a quotation or order write carries, in place, and set `is_igst`.

    Runs on a create, or when the write names any GST field; other edits leave stored details alone. A GSTIN must
    be well formed and pass its check character; the GST type follows from it when not given; the place of supply
    defaults to the GSTIN's state (an export: Other Country) and may be set apart from it (billed to one state,
    delivered to another). A Registered, Composition or SEZ buyer needs a GSTIN, an export buyer has none."""
    prev = prev or {}
    if prev and not touched(doc):
        return
    merged = {f: (doc[f] if f in doc else prev.get(f)) for f in FIELDS}
    gstin = clean_gstin(merged["gstin"])
    if gstin:
        problem = gstin_problem(gstin)
        if problem:
            raise GstError(problem)
    kind = gst_type(merged["gst_type"])
    if not kind or (kind == "Unregistered" and gstin and "gst_type" not in doc):
        kind = "Registered" if gstin else "Unregistered"
    if kind == "Unregistered" and gstin:
        raise GstError("An unregistered buyer has no GSTIN. Choose Registered (or Composition / SEZ), or clear the "
                       "GSTIN.")
    if kind in NEEDS_GSTIN and not gstin:
        raise GstError(f"A {kind} buyer needs their GSTIN. Enter it, or choose Unregistered.")
    if kind == "Export" and gstin:
        raise GstError("An export buyer has no Indian GSTIN. Clear the GSTIN, or choose another GST type.")
    pos = state_name(merged["place_of_supply"])
    if not pos:
        pos = "Other Country" if kind == "Export" else state_of_gstin(gstin)
    if kind != "Export" and pos == "Other Country":
        raise GstError("Other Country is the place of supply for an export only. Choose GST type Export, or an "
                       "Indian state.")
    legal = re.sub(r"\s+", " ", str(merged["gst_legal_name"] or "")).strip()[:120]
    doc.update(gst_type=kind, gstin=gstin, gst_legal_name=legal, place_of_supply=pos,
               is_igst=interstate(pos, home_state, kind))


# What a customer reads on a quotation (docs/GST_DETAILS.md "GST rate on quotations"): the GST rate is printed
# only at the standard 18%. A rate below it was negotiated (part of the value billed, an effective rate), so the
# quotation shows the GST in rupees and the grand total, never the percentage. Staff still see and set the rate.
STANDARD_QUOTE_RATE = 18.0

# "GST @ 9%", "GST (9%)", "GST 9%", "GST at 9%", "GST of 9%", "CGST @ 4.5 %", "IGST(12%)": a GST word with the rate
# right after it; and "9% GST" / "9 % CGST": the rate right before it.
_GST_WITH_RATE = re.compile(r"\b((?:[CSI]|UT)?GST)\s*(?:(?:@|\bat\b|\bof\b)\s*\d+(?:\.\d+)?\s*%|\(\s*\d+(?:\.\d+)?\s*%\s*\)"
                           r"|\d+(?:\.\d+)?\s*%)", re.IGNORECASE)
_RATE_BEFORE_GST = re.compile(r"(?<![\w.])\d+(?:\.\d+)?\s*%\s*(?=(?:[CSI]|UT)?GST\b)", re.IGNORECASE)


def quote_rate(tax_pct: Any) -> float:
    """A quotation's GST rate as a number: blank means the standard 18%, as everywhere else on a quotation."""
    try:
        return float(tax_pct) if tax_pct not in (None, "") else STANDARD_QUOTE_RATE
    except (TypeError, ValueError):
        return STANDARD_QUOTE_RATE


def shows_rate(tax_pct: Any) -> bool:
    """True when a quotation may print this GST rate: only the standard 18%."""
    return abs(quote_rate(tax_pct) - STANDARD_QUOTE_RATE) < 0.005


def hide_rate(text: Any, tax_pct: Any) -> str:
    """`text` as a customer reads it: below or above 18% every "GST @ 9%" / "GST (9%)" in it is just "GST"; at 18%
    it is unchanged. Only a rate written right after GST / CGST / SGST / IGST is touched, not other percentages
    (a 50% advance stays)."""
    text = str(text if text is not None else "")
    if shows_rate(tax_pct):
        return text
    return _RATE_BEFORE_GST.sub("", _GST_WITH_RATE.sub(lambda m: m.group(1), text))


def tax_label_rows(tax_total: Any, tax_pct: Any, is_igst: bool, mixed: bool = False) -> list:
    """[(label, amount)] for the GST on a printed quotation once its place of supply is known: "IGST @ 18%", or
    "CGST @ 9%" and "SGST @ 9%". `mixed` (lines at more than one rate) leaves the rate off, and so does any rate
    other than 18% (a negotiated rate is not printed, see `shows_rate`)."""
    parts = split(tax_total, is_igst)
    pct = quote_rate(tax_pct)
    mixed = mixed or not shows_rate(pct)
    if is_igst:
        return [("IGST" if mixed else f"IGST @ {pct:g}%", parts["igst"])]
    half = "" if mixed else f" @ {pct / 2:g}%"
    return [(f"CGST{half}", parts["cgst"]), (f"SGST{half}", parts["sgst"])]
