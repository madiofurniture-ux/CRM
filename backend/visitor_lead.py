"""What a lead takes from the walk-in (visitor) it was made from (docs/VISITOR_TO_LEAD.md).

Pure functions, no database. server.visitor_to_lead builds a new lead with `lead_fields`; when the walk-in joins a lead
that already exists, and when Data check fills older leads (data_check.fill_from_visitors), `blank_fills` gives only the
fields the lead has empty, so nothing a person typed on the lead is ever overwritten.

Reference (who referred them) is text plus an optional link: `reference_type` architect / customer / staff / partner /
contact and `reference_id` (the record's id; a partner is a name only, e.g. "Navaki"). A walk-in's linked architect wins,
then its referral partner (`referred_by`), then its own reference text, then the source (as the lead form's default)."""
from __future__ import annotations

from typing import Optional

REFERENCE_TYPES = ("architect", "customer", "staff", "partner", "contact")


def _s(v) -> str:
    return str(v or "").strip()


def split_name(name: str) -> tuple[str, str]:
    """"Ravi Kumar Reddy" → ("Ravi", "Kumar Reddy"), as the screens split an older one-box name."""
    parts = _s(name).split()
    if not parts:
        return "", ""
    return parts[0], " ".join(parts[1:])


def is_architect_visit(visitor: dict) -> bool:
    """An architect who came to the store on their own: not a customer, never made into a lead."""
    return _s(visitor.get("visit_kind")).lower() == "architect"


def architect_came(visitor: dict) -> bool:
    """A customer's walk-in where the linked architect came to the store with them."""
    return bool(visitor.get("architect_came")) and bool(_s(visitor.get("reference_id"))) and not is_architect_visit(visitor)


def divisions(visitor: dict) -> list:
    out = [d for d in visitor.get("divisions") or [] if d]
    if not out and visitor.get("division"):
        out = [visitor["division"]]
    return out


def reference(visitor: dict, source: str = "") -> dict:
    """{reference, reference_type, reference_id} for a lead made from this walk-in."""
    if _s(visitor.get("reference_id")):
        return {"reference": _s(visitor.get("reference")) or _s(source) or "Architect",
                "reference_type": "architect", "reference_id": _s(visitor["reference_id"])}
    if _s(visitor.get("referred_by")):
        return {"reference": _s(visitor["referred_by"]), "reference_type": "partner", "reference_id": ""}
    if _s(visitor.get("referrer_customer_id")):     # Visitor type "Referred by customer" (docs/FOOTFALL.md)
        return {"reference": _s(visitor.get("reference")) or "Customer", "reference_type": "customer",
                "reference_id": _s(visitor["referrer_customer_id"])}
    if _s(visitor.get("reference")):
        return {"reference": _s(visitor["reference"]), "reference_type": "", "reference_id": ""}
    return {"reference": _s(source) or _s(visitor.get("source")) or "Walk-in", "reference_type": "", "reference_id": ""}


def source(visitor: dict) -> str:
    """A walk-in logged with a Source keeps it; "Architect" wins when one is linked (the Lead screen's Architect flow
    expects it). Older walk-ins without a Source: the referral partner, else the reference text, else "Walk-in"."""
    if _s(visitor.get("reference_id")):
        return "Architect"
    return _s(visitor.get("source")) or _s(visitor.get("referred_by")) or _s(visitor.get("reference")) or "Walk-in"


def remark_entries(visitor: dict) -> list:
    """The walk-in's remarks (a list of {text, at}, or an older plain string) as lead notes, oldest first, plus the
    site-visit note when there is one. Each keeps its own date; the author is unknown, so it says where it came from."""
    raw = visitor.get("remarks")
    if isinstance(raw, str):
        raw = [{"text": raw}] if raw.strip() else []
    out = []
    for r in raw if isinstance(raw, list) else []:
        if isinstance(r, str):
            r = {"text": r}
        if isinstance(r, dict) and _s(r.get("text")):
            out.append({"text": _s(r["text"]), "created_at": r.get("at") or visitor.get("created_at") or "",
                        "author_name": "From walk-in"})
    if architect_came(visitor):
        out.insert(0, {"text": f"Came to the store with architect {_s(visitor.get('reference')) or 'linked on the walk-in'}",
                       "created_at": visitor.get("created_at") or "", "author_name": "From walk-in"})
    if _s(visitor.get("site_visit")):
        out.append({"text": f"Site visit: {_s(visitor['site_visit'])}",
                    "created_at": visitor.get("created_at") or "", "author_name": "From walk-in"})
    return out


def lead_fields(visitor: dict, today: str) -> dict:
    """Everything a new lead carries over from the walk-in (the caller adds id, stage, tenant and the rest)."""
    first, last = _s(visitor.get("first_name")), _s(visitor.get("surname"))
    if not first and not last:
        first, last = split_name(visitor.get("name"))
    src = source(visitor)
    ref = reference(visitor, src)
    divs = divisions(visitor)
    notes = remark_entries(visitor)
    attended = _s(visitor.get("attend_person"))
    has_architect = ref["reference_type"] == "architect"
    return {
        "name": _s(visitor.get("name")) or " ".join(p for p in (first, last) if p),
        "first_name": first, "surname": last,
        "phone": _s(visitor.get("phone")),
        "phone_country_code": _s(visitor.get("phone_country_code")) or "+91",
        # The enquiry date is the day they walked in, not the day someone pressed Convert.
        "date": _s(visitor.get("date")) or today,
        "location": _s(visitor.get("location")),
        "source": src,
        **ref,
        "architect_id": ref["reference_id"] if has_architect else "",
        "architect_name": ref["reference"] if has_architect else "",
        "architect_came": has_architect and architect_came(visitor),
        "requirement": _s(visitor.get("requirement")),
        # `remarks` stays a plain string for the list filter and CSV export: the latest walk-in note.
        "remarks": notes[-1]["text"] if notes else "",
        "remarks_history": notes,
        "assigned_to": attended,
        "assigned_to_id": _s(visitor.get("attend_person_id")),
        # Shared credit on the walk-in carries over, the attending person still first (docs/STAFF_NAMES.md).
        "team_credit": [dict(t) for t in (visitor.get("team_credit") or []) if isinstance(t, dict)],
        "attended_by": attended,
        "value": visitor.get("ticket_value") or 0,
        "customer_id": _s(visitor.get("customer_id")),
        "shortlist": list(visitor.get("shortlist") or []),
        "divisions": divs,
        "division": (divs or [""])[0],
    }


# Fields `blank_fills` may fill on an existing lead. Not: name / phone (a lead's own), source / stage / owner (a person's
# decision on the lead), shortlist / divisions (merged by visitor_to_lead itself), value (0 is a real figure).
FILLABLE = ("first_name", "surname", "location", "requirement", "attended_by", "customer_id", "phone_country_code")


def _blank(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, list) and not v)


def blank_fills(lead: dict, visitor: dict, today: str = "") -> dict:
    """The walk-in's details for the fields this lead has empty. Never changes a value the lead already holds.
    Reference is filled (with its link) only when the lead has no reference text at all; a reference that is just the
    source repeated (the form's default) gains the walk-in's architect / partner link when the text is the same."""
    want = lead_fields(visitor, today)
    out = {k: want[k] for k in FILLABLE if _blank(lead.get(k)) and not _blank(want.get(k))}
    if "phone_country_code" in out and out["phone_country_code"] == "+91" and _blank(lead.get("phone_country_code")):
        out.pop("phone_country_code")          # +91 is already what a blank code means
    if _blank(lead.get("reference")):
        out.update({k: want[k] for k in ("reference", "reference_type", "reference_id") if not _blank(want[k])})
    elif (_blank(lead.get("reference_id")) and want["reference_id"]
          and _s(lead.get("reference")).lower() == want["reference"].lower()):
        out.update({"reference_type": want["reference_type"], "reference_id": want["reference_id"]})
    if _blank(lead.get("assigned_to")) and _blank(lead.get("assigned_to_id")) and want["assigned_to"]:
        out["assigned_to"], out["assigned_to_id"] = want["assigned_to"], want["assigned_to_id"]
        if want["team_credit"] and _blank(lead.get("team_credit")):
            out["team_credit"] = want["team_credit"]
    if _blank(lead.get("remarks_history")) and want["remarks_history"]:
        if _blank(lead.get("remarks")):
            out["remarks_history"] = want["remarks_history"]
            out["remarks"] = want["remarks"]
        else:
            # An older lead keeps its one plain remark (first, as the screens already show it); the walk-in's notes follow.
            legacy = {"text": _s(lead["remarks"]), "created_at": lead.get("created_at") or "", "author_name": ""}
            out["remarks_history"] = [legacy] + want["remarks_history"]
    return out


def architect_fills(lead: dict, visitor: dict) -> dict:
    """The walk-in's architect (picked as its Reference, whether or not they came along) on a lead that has none, so
    the architect isn't entered again on the lead; and the "came with the customer" mark when the architect came and
    the lead's architect is that one. The caller checks the architect is this company's."""
    rid, name = _s(visitor.get("reference_id")), _s(visitor.get("reference"))
    if not rid or is_architect_visit(visitor):
        return {}
    out = {}
    if _blank(lead.get("architect_id")):
        out["architect_id"], out["architect_name"] = rid, name
    if architect_came(visitor) and not lead.get("architect_came") and _s(lead.get("architect_id") or rid) == rid:
        out["architect_came"] = True
    return out


def clean_reference_type(v: Optional[str]) -> str:
    v = _s(v).lower()
    return v if v in REFERENCE_TYPES else ""
