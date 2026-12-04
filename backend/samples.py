"""Sample Library (docs/PRODUCT_SETS_AND_SAMPLES.md "Samples"): the fabric and leather swatches, swatch books and
MAP finish boards the showroom lends out, with who has each one and when it is due back.

One object, three record types (Salesforce "record types": one object, a different set of fields per kind):

- ``fabric``   swatch / swatch book: collection, colour, composition, grade, rub count (Martindale);
- ``leather``  swatch: collection, colour, leather type / finish (aniline, semi-aniline, nappa…), thickness;
- ``finish``   MAP finish sample: size, finish (texture), colour / shade code, substrate, and, when it was made for
               a customer's approval, who it was made for and whether they approved it.

A sample has ``copies`` (how many physical pieces of it there are). A check-out (``sample_checkouts``) lends some
of them to a customer, lead, architect, project or a staff member until a due date; it ends Returned, Kept (the
customer keeps it: a copy fewer) or Lost (likewise). Free = copies − pieces out.

Pure functions; the routes are in server.py ("Sample Library" block)."""
from __future__ import annotations

import re
from datetime import date
from typing import Iterable, Optional

RECORD_TYPES = {
    "fabric": "Fabric swatch",
    "leather": "Leather swatch",
    "finish": "MAP finish sample",
    "other": "Other sample",
}
STATUSES = ("Available", "Discontinued", "Lost")        # stored; "Checked out" is worked out from the check-outs
APPROVALS = ("", "Pending", "Approved", "Rejected")      # a MAP sample made for a customer
TO_TYPES = {"customer": "Customer", "lead": "Lead", "architect": "Architect", "project": "Project",
            "staff": "Staff", "other": "Other"}
OUTCOMES = {"returned": "Returned", "kept": "Kept", "lost": "Lost"}
OPEN = "Out"
DEFAULT_DAYS = 7
MAX_COPIES = 500

TEXT_FIELDS = {
    "name": 120, "code": 60, "collection": 80, "vendor_id": 60, "vendor_code": 60, "colour_name": 60,
    "colour_code": 40, "finish": 80, "material": 120, "size": 60, "grade": 20, "substrate": 60,
    "thickness": 30, "location": 80, "notes": 600, "division": 40, "customer_id": 60, "lead_id": 60,
    "project_id": 60, "made_for_name": 120,
}
# Which fields each record type shows (the screen reads this; every field is kept whatever the type).
TYPE_FIELDS = {
    "fabric": ["collection", "colour_name", "colour_code", "material", "grade", "rub_count", "size"],
    "leather": ["collection", "colour_name", "colour_code", "finish", "material", "thickness", "size"],
    "finish": ["finish", "colour_name", "colour_code", "size", "width_mm", "height_mm", "substrate", "approval"],
    "other": ["collection", "colour_name", "colour_code", "finish", "material", "size"],
}
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _num(v, *, lo: float = 0, hi: float = 10 ** 7) -> Optional[float]:
    if v in (None, ""):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{v!r} is not a number")
    if not lo <= f <= hi:
        raise ValueError(f"{f:g} is out of range")
    return f


def clean(payload: dict, existing: Optional[dict] = None) -> dict:
    """The fields a person may set on a sample, checked. Raises ValueError with a sentence for the screen."""
    p = dict(payload or {})
    out: dict = {}
    for k, n in TEXT_FIELDS.items():
        if k in p:
            out[k] = str(p.get(k) or "").strip()[:n]
    rt = str(p.get("record_type") or (existing or {}).get("record_type") or "fabric").strip().lower()
    if rt not in RECORD_TYPES:
        raise ValueError("Sample type must be fabric, leather, finish or other")
    out["record_type"] = rt
    name = out.get("name", (existing or {}).get("name", ""))
    if not name:
        # A MAP board is often known by its finish and shade; a swatch by collection and colour.
        parts = [out.get("finish") if rt == "finish" else out.get("collection"), out.get("colour_name"),
                 out.get("colour_code")]
        name = " ".join(x for x in parts if x)[:120]
    if not name:
        raise ValueError("Give the sample a name (or its collection / finish and colour)")
    out["name"] = name
    if "colour_hex" in p:
        hx = str(p.get("colour_hex") or "").strip()
        if hx and not _HEX.match(hx):
            raise ValueError("Colour must be like #A0522D")
        out["colour_hex"] = hx.upper()
    if "copies" in p or existing is None:
        c = _num(p.get("copies", 1), lo=0, hi=MAX_COPIES)
        if c is None or c != int(c):
            raise ValueError("Copies must be a whole number")
        out["copies"] = int(c)
    for k, hi in (("width_mm", 10000), ("height_mm", 10000), ("rub_count", 10 ** 7)):
        if k in p:
            out[k] = _num(p.get(k), hi=hi)
    if "status" in p:
        st = str(p.get("status") or "Available")
        if st not in STATUSES:
            raise ValueError(f"Status must be one of {', '.join(STATUSES)}")
        out["status"] = st
    elif existing is None:
        out["status"] = "Available"
    if "approval" in p:
        ap = str(p.get("approval") or "")
        if ap not in APPROVALS:
            raise ValueError("Approval must be Pending, Approved or Rejected")
        out["approval"] = ap
    if rt == "finish" and not out.get("size") and (out.get("width_mm") or out.get("height_mm")):
        w, h = out.get("width_mm"), out.get("height_mm")
        out["size"] = " × ".join(f"{x:g}" for x in (w, h) if x) + " mm"
    if "tags" in p:
        out["tags"] = [str(t).strip()[:30] for t in (p.get("tags") or []) if str(t).strip()][:12]
    return out


def out_qty(checkouts: Iterable[dict]) -> int:
    return int(sum(int(c.get("qty") or 0) for c in checkouts or [] if c.get("status") == OPEN))


def state(sample: dict, checkouts: Iterable[dict]) -> dict:
    """copies / out / free and the status a person reads: Checked out when every copy is out."""
    copies = int(sample.get("copies") or 0)
    out = out_qty(checkouts)
    free = max(0, copies - out)
    shown = sample.get("status") or "Available"
    if shown == "Available" and copies and free == 0:
        shown = "Checked out"
    return {"copies": copies, "out": out, "free": free, "status_shown": shown}


def due_state(checkout: dict, today: str) -> str:
    """overdue / today / "" for an open check-out (lib/statusColors.js dueState reads the same words)."""
    if checkout.get("status") != OPEN or not checkout.get("due_date"):
        return ""
    d = str(checkout["due_date"])[:10]
    return "overdue" if d < today else "today" if d == today else ""


def default_due(out_date: str, days: int = DEFAULT_DAYS) -> str:
    from datetime import timedelta
    return (date.fromisoformat(out_date[:10]) + timedelta(days=days)).isoformat()


def clean_checkout(p: dict, today: str) -> dict:
    to_type = str(p.get("to_type") or "").strip().lower()
    if to_type not in TO_TYPES:
        raise ValueError("Say who it goes to: customer, lead, architect, project, staff or other")
    to_name = str(p.get("to_name") or "").strip()[:120]
    to_id = str(p.get("to_id") or "").strip()[:60]
    if not to_name and not to_id:
        raise ValueError("Say who takes the sample")
    try:
        qty = int(p.get("qty") or 1)
    except (TypeError, ValueError):
        raise ValueError("Copies must be a whole number")
    if qty < 1:
        raise ValueError("Lend at least one copy")
    out_date = str(p.get("out_date") or today)[:10]
    due = str(p.get("due_date") or "")[:10] or default_due(out_date)
    for d in (out_date, due):
        try:
            date.fromisoformat(d)
        except ValueError:
            raise ValueError(f"{d!r} is not a date")
    if due < out_date:
        raise ValueError("The due date is before the day it goes out")
    return {"to_type": to_type, "to_id": to_id, "to_name": to_name, "qty": qty, "out_date": out_date,
            "due_date": due, "purpose": str(p.get("purpose") or "").strip()[:200],
            "phone": str(p.get("phone") or "").strip()[:20]}


def summary(samples: list, checkouts: list, today: str) -> dict:
    """Counts for the list's header tiles and the "by type" report."""
    by_sample: dict = {}
    for c in checkouts:
        by_sample.setdefault(c.get("sample_id"), []).append(c)
    by_type = {k: {"type": k, "label": v, "samples": 0, "copies": 0, "out": 0} for k, v in RECORD_TYPES.items()}
    for s in samples:
        st = state(s, by_sample.get(s.get("id"), []))
        row = by_type.setdefault(s.get("record_type") or "other",
                                 {"type": s.get("record_type"), "label": s.get("record_type"), "samples": 0,
                                  "copies": 0, "out": 0})
        row["samples"] += 1
        row["copies"] += st["copies"]
        row["out"] += st["out"]
    open_ = [c for c in checkouts if c.get("status") == OPEN]
    return {"samples": len(samples), "out": sum(int(c.get("qty") or 0) for c in open_),
            "checkouts_open": len(open_),
            "overdue": sum(1 for c in open_ if due_state(c, today) == "overdue"),
            "due_today": sum(1 for c in open_ if due_state(c, today) == "today"),
            "by_type": [r for r in by_type.values() if r["samples"]]}


def next_no(existing: Iterable[str], prefix: str) -> str:
    n = 0
    for code in existing or []:
        m = re.fullmatch(rf"{re.escape(prefix)}-(\d+)", str(code or ""))
        if m:
            n = max(n, int(m.group(1)))
    return f"{prefix}-{n + 1:04d}"
