"""People extras for customers and architects: birthday, anniversary, custom special dates, a profile photo,
and links between people (family members, partner firms). Pure helpers; the routes are the "People" block of
server.py.

The dates live on the customer / architect record itself (`birth_date`, `anniversary`, `special_dates`) but are
not fields of the Customer / Architect models, so a normal form save never touches them: they are written only
through PUT /people/{kind}/{id}/dates. Photos are small data URLs in `profile_photos` (one per person), so they
work without file storage and never ride along in list responses. Links are rows of `people_links`, readable from
both sides.
"""
from __future__ import annotations

import base64
import re
from datetime import date, timedelta

KINDS = {"customer": ("customers", "customers"), "architect": ("architects", "architects")}   # kind -> (collection, module)
RELATIONS = ("Family", "Spouse", "Parent", "Child", "Sibling", "Partner firm", "Colleague", "Referred by", "Other")
MAX_SPECIAL = 20
MAX_PHOTO_BYTES = 200_000
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATA_URL = re.compile(r"^data:image/(jpeg|png|webp);base64,([A-Za-z0-9+/=\s]+)$")


class PeopleError(ValueError):
    pass


def clean_date(value, label: str) -> str:
    """"" or a real calendar date as YYYY-MM-DD."""
    v = str(value or "").strip()
    if not v:
        return ""
    if not _ISO.match(v):
        raise PeopleError(f"{label} must be a date (YYYY-MM-DD)")
    try:
        date.fromisoformat(v)
    except ValueError:
        raise PeopleError(f"{label} isn't a real date")
    return v


def clean_dates(body: dict) -> dict:
    """The dates part of a person: birthday, anniversary and up to 20 labelled special dates."""
    special = []
    for i, row in enumerate(body.get("special_dates") or []):
        if not isinstance(row, dict):
            raise PeopleError("Each special date needs a label and a date")
        label = str(row.get("label") or "").strip()[:60]
        d = clean_date(row.get("date"), f"Special date {i + 1}")
        if not label and not d:
            continue                                   # an empty row left in the form
        if not label or not d:
            raise PeopleError(f"Special date {i + 1} needs both a label and a date")
        special.append({"label": label, "date": d})
    if len(special) > MAX_SPECIAL:
        raise PeopleError(f"At most {MAX_SPECIAL} special dates")
    return {"birth_date": clean_date(body.get("birth_date"), "Birthday"),
            "anniversary": clean_date(body.get("anniversary"), "Anniversary"),
            "special_dates": special}


def clean_photo(data_url: str) -> str:
    m = _DATA_URL.match(str(data_url or "").strip())
    if not m:
        raise PeopleError("The photo must be a JPEG, PNG or WebP image")
    try:
        raw = base64.b64decode(re.sub(r"\s", "", m.group(2)), validate=True)
    except Exception:
        raise PeopleError("The photo couldn't be read")
    if len(raw) > MAX_PHOTO_BYTES:
        raise PeopleError("The photo is too large (keep it under 200 KB)")
    return f"data:image/{m.group(1)};base64,{base64.b64encode(raw).decode()}"


def next_occurrence(iso: str, today: date) -> date | None:
    """The next time (today or later) this month/day comes round. 29 February falls on 28 February in other years."""
    try:
        d = date.fromisoformat(str(iso or ""))
    except ValueError:
        return None
    for year in (today.year, today.year + 1):
        try:
            when = date(year, d.month, d.day)
        except ValueError:                               # 29 Feb in a non-leap year
            when = date(year, 2, 28)
        if when >= today:
            return when
    return None


def upcoming(person: dict, kind: str, start: date, end: date) -> list:
    """This person's birthday / anniversary / special dates falling between start and end (inclusive)."""
    out = []
    items = [("birthday", "Birthday", person.get("birth_date")), ("anniversary", "Anniversary", person.get("anniversary"))]
    items += [("special", s.get("label") or "Special date", s.get("date")) for s in person.get("special_dates") or []]
    for what, label, iso in items:
        when = next_occurrence(iso, start)
        if not when or when > end:
            continue
        born = date.fromisoformat(iso)
        years = when.year - born.year
        out.append({"date": when.isoformat(), "what": what, "label": label, "years": years if years > 0 else None,
                    "person": {"kind": kind, "id": person.get("id", ""), "public_id": person.get("public_id", ""),
                               "name": person.get("name", ""), "phone": person.get("phone", "")}})
    return out


def window(start: str = "", days: int = 30, today: date | None = None) -> tuple[date, date]:
    """[start, start + days] with start defaulting to today; at most a year."""
    first = date.fromisoformat(start) if start and _ISO.match(start) else (today or date.today())
    return first, first + timedelta(days=max(0, min(int(days or 30), 366)))
