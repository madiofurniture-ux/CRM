"""Visitor type: one clear answer, on every walk-in, to "who came to the store?" (docs/FOOTFALL.md).

The owner tracks walk-ins to see how many people arrive at the store, split by how they came:

    regular              Regular walk-in (came on their own)
    architect_referral   Referred by an architect          (reference_id = that Architect)
    customer_referral    Referred by a customer            (referrer_customer_id = that Customer)
    navaki               Referred by Navaki                (referred_by = "Navaki")
    architect            An architect visiting on their own (visit_kind = "architect", never a customer or a lead)
    with_architect       A visitor who came with their architect (architect_came, reference_id = that Architect)

The screen sends `visit_type`; the server (server._shape_visit_type) turns it into the older fields above, which
the lead conversion, Data check and reports already read, and stores `visit_type` beside them. Walk-ins saved before
the type existed (or by an import) get one worked out from those fields (`derive`), so nothing old needs editing:
with no sign of a referral they read as a regular walk-in.

Pure functions, no database."""
from __future__ import annotations

import re
from typing import Iterable, Optional

VISIT_TYPES = ("regular", "architect_referral", "customer_referral", "navaki", "architect", "with_architect")
LABELS = {
    "regular": "Regular walk-in",
    "architect_referral": "Referred by architect",
    "customer_referral": "Referred by customer",
    "navaki": "Referred by Navaki",
    "architect": "Architect (on their own)",
    "with_architect": "Visitor with architect",
}
NEEDS_ARCHITECT = ("architect_referral", "with_architect", "architect")
NAVAKI = re.compile(r"navaki", re.I)
_ARCH_TEXT = re.compile(r"^\s*(ar\.?|arch\.?|architect)\b", re.I)


def _s(v) -> str:
    return str(v or "").strip()


def _phone(v) -> str:
    d = re.sub(r"\D", "", str(v or ""))
    return d[-10:] if len(d) >= 10 else ""


def clean(value) -> Optional[str]:
    """A visit type as sent by a screen ("" / None = not sent), or ValueError for an unknown one."""
    v = _s(value).lower().replace("-", "_").replace(" ", "_")
    if not v:
        return None
    if v not in VISIT_TYPES:
        raise ValueError(f"visit_type must be one of: {', '.join(VISIT_TYPES)}")
    return v


def derive(visitor: dict, navaki_phones: Iterable[str] = ()) -> str:
    """The type of a walk-in from its fields, for one saved without a visit type."""
    if _s(visitor.get("visit_kind")).lower() == "architect":
        return "architect"
    if (NAVAKI.search(_s(visitor.get("referred_by"))) or NAVAKI.search(_s(visitor.get("reference")))
            or (_phone(visitor.get("phone")) and _phone(visitor.get("phone")) in set(navaki_phones or ()))):
        return "navaki"
    if _s(visitor.get("reference_id")):
        return "with_architect" if visitor.get("architect_came") else "architect_referral"
    if _s(visitor.get("referrer_customer_id")):
        return "customer_referral"
    if _ARCH_TEXT.match(_s(visitor.get("reference"))):
        return "architect_referral"
    return "regular"


def type_of(visitor: dict, navaki_phones: Iterable[str] = ()) -> str:
    """The type a report counts a walk-in under. A type someone picked wins; "regular" (or none) still counts as
    Navaki when the phone is on a Navaki referral lead, as Analytics → Walk-ins always has (they were sent by Navaki
    even if the person at the desk didn't know)."""
    try:
        picked = clean(visitor.get("visit_type"))
    except ValueError:
        picked = None
    if picked and picked != "regular":
        return picked
    derived = derive(visitor, navaki_phones)
    return "navaki" if derived == "navaki" else (picked or derived)


def label(key: str) -> str:
    return LABELS.get(key, LABELS["regular"])
