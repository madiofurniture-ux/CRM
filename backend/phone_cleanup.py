"""Phone numbers on people's records put in one standard form (docs/PHONE_NUMBERS.md "Fixing older numbers").

Every person record keeps its number Salesforce-style as two fields: `phone_country_code` ("+91") and `phone`, the
national number as bare digits ("9876543210"); together they are the E.164 number (+919876543210). Records saved
before the country code was asked for, or loaded from spreadsheets / Tally, hold the number as it was typed
("+91 98765-43210", "09876543210", "919876543210") and often no country code at all.

`plan` reads those records and says, for each, what the standard form is (`lifecycle.split_phone`, the same rule
every save uses). Numbers that can't be read (two numbers in one field, too few digits, a landline under +91) are
never changed: they are listed for a person to correct on the record. Pure helpers; server.py's "Phone numbers" block
reads, writes and keeps an undo record (`phone_fix_runs`).
"""
from __future__ import annotations

import re
from typing import Iterable

import lifecycle as lc

# The person records with a phone + country code pair, as the clean-up screen names them.
COLLECTIONS = {"customers": "Customers", "contacts": "Contacts", "architects": "Architects", "leads": "Leads",
               "visitors": "Walk-ins"}
FIELDS = {"_id": 0, "id": 1, "name": 1, "phone": 1, "phone_country_code": 1}


def _why_not(phone: str, code: str) -> str:
    """Why a number can't be put in standard form, in words for the person fixing it."""
    digits = re.sub(r"\D", "", phone)
    if re.search(r"\d\s*[/,;]\s*\d|\d\s+or\s+\d", phone, re.I):
        return "holds more than one number"
    if not digits:
        return "has no digits"
    if code == "+91":
        if len(digits) < 10:
            return f"has {len(digits)} digits, an Indian mobile has 10"
        for c in lc.KNOWN_COUNTRY_CODES:
            if c != "+91" and digits.startswith(c[1:]) and len(digits) - len(c) + 1 >= 6:
                return f"looks like a {c} number: pick {c} as its country code"
        if len(digits) == 10:
            return "is not a mobile number (landline?)"
        return f"has {len(digits)} digits, an Indian mobile has 10"
    return f"has {len(digits)} digits"


def plan_one(rec: dict) -> dict | None:
    """What one record's number becomes: None when it is already standard (or empty), else
    {"status": "fix", phone, phone_country_code} or {"status": "review", "why"}."""
    raw = rec.get("phone")
    if raw is None or not str(raw).strip():
        return None
    text = str(raw).strip()
    code = lc.clean_country_code(rec.get("phone_country_code")) or "+91"
    try:
        new_code, digits = lc.split_phone(text, code)
    except ValueError:
        return {"status": "review", "why": _why_not(text, code)}
    if raw == digits and rec.get("phone_country_code") == new_code:
        return None
    return {"status": "fix", "phone": digits, "phone_country_code": new_code}


def plan(rows_by_collection: dict) -> dict:
    """{collection: [records]} -> per collection the fixes and the numbers for a person to look at, plus counts."""
    out = {"collections": {}, "fix": 0, "review": 0, "ok": 0}
    for coll, rows in rows_by_collection.items():
        fixes, review, ok = [], [], 0
        for r in rows or []:
            p = plan_one(r)
            if p is None:
                ok += 1 if str(r.get("phone") or "").strip() else 0
            elif p["status"] == "fix":
                fixes.append({"id": r.get("id"), "name": r.get("name", ""), "before": r.get("phone"),
                              "before_code": r.get("phone_country_code"), "phone": p["phone"],
                              "phone_country_code": p["phone_country_code"]})
            else:
                review.append({"id": r.get("id"), "name": r.get("name", ""), "phone": str(r.get("phone") or ""),
                               "phone_country_code": r.get("phone_country_code") or "", "why": p["why"]})
        out["collections"][coll] = {"label": COLLECTIONS.get(coll, coll), "fix": fixes, "review": review, "ok": ok}
        out["fix"] += len(fixes)
        out["review"] += len(review)
        out["ok"] += ok
    return out


def preview(full: dict, sample: int = 200) -> dict:
    """The plan cut down for the screen: counts plus the first `sample` rows of each list."""
    cols = {}
    for coll, c in full["collections"].items():
        cols[coll] = {"label": c["label"], "fix_count": len(c["fix"]), "review_count": len(c["review"]), "ok": c["ok"],
                      "fix": c["fix"][:sample], "review": c["review"][:sample]}
    return {"collections": cols, "fix": full["fix"], "review": full["review"], "ok": full["ok"]}


def changes(full: dict) -> Iterable[tuple]:
    """(collection, record id, new fields, old fields) for every fix."""
    for coll, c in full["collections"].items():
        for f in c["fix"]:
            new = {"phone": f["phone"], "phone_country_code": f["phone_country_code"]}
            old = {"phone": f["before"], "phone_country_code": f["before_code"]}
            yield coll, f["id"], new, old
