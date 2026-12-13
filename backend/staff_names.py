"""Staff names on records (docs/STAFF_NAMES.md): one person, one identity.

Walk-ins (`attend_person`), leads (`assigned_to`), quotations and orders (`by_user`) store the person handling them as a
display name, with the staff account's id beside it when it was picked from the list (`*_id`). Older records loaded from
the enquiry book (AF Sheet) carry whatever was typed there: "GK", "G.K", "Gk ", "Rooth/Gk", "Rooth and Gk", "#NAME?".

Salesforce and Dynamics 365 both make the owner a lookup to a user record, never free text, and keep shared credit
separately: Salesforce Opportunity Splits (each person's percentage of the amount, adding up to 100) on top of the
Opportunity Team, Dynamics 365 the owner plus a sales team / connection roles. The CRM follows that shape:

- one owner per record, resolved to a staff account (name + id), and
- an optional `team_credit` list [{id, name, pct}] when two or three people handled it together. The owner is always in
  it; the percentages add up to 100. Counts credit each person on the team in full (Salesforce team reports); money is
  shared by the percentages (Salesforce splits).

Pure functions only: the server and the one-off migration (tools/staff_names_migrate.py) read users and settings and
pass them in. The confirmed mapping of old spellings ("aliases") lives in settings `staff_aliases`:
{"<variant key>": ["<user id>", ...]}; an empty list means "nobody" (junk such as "#NAME?" or "c" becomes Unassigned).
"""
from __future__ import annotations

import re
from typing import Iterable, Optional

import record_owners

# The records whose person can be shared (team credit): (name field, id field), as record_owners keeps them.
OWNER_FIELDS = {c: record_owners.OWNER_FIELDS[c] for c in ("visitors", "leads", "quotes", "sales")}
MAX_TEAM = 3
UNASSIGNED = "Unassigned"

# "Rooth/Gk", "Rooth\Gk", "GK/ Rooth", "Rooth and Gk", "Nenmu & Rooth", "Jagdeesh&Rooth", "Rooth, GK", "Rooth + GK".
_JOINT = re.compile(r"\s*(?:/|\\|&|\+|,|\band\b)\s*", re.IGNORECASE)


def _s(v) -> str:
    return str(v or "").strip()


def key(name) -> str:
    """How a typed name is compared: spacing and capitals aside ("Rooth " = "rooth")."""
    return record_owners.name_key(name)


def parts(name) -> list:
    """The people a typed name holds: "Rooth/Gk" -> ["Rooth", "Gk"]. One name stays one part. A hyphen is not a
    separator ("GK - Ganesh Kumar" is one person written two ways, "Rooth-Online" one person and a channel)."""
    text = _s(name)
    if not text:
        return []
    out = [p.strip() for p in _JOINT.split(text) if p and p.strip()]
    return out or [text]


class Staff:
    """The company's people and the confirmed old spellings, for resolving a typed name to accounts."""

    def __init__(self, users: Iterable[dict] = (), aliases: Optional[dict] = None):
        self.by_id: dict = {}
        self.by_key: dict = {}
        for u in users or ():
            uid, name = _s(u.get("id")), _s(u.get("name"))
            if not uid or not name:
                continue
            self.by_id[uid] = {"id": uid, "name": name, "active": u.get("active") is not False,
                               "shared": bool(u.get("shared_login"))}
            if u.get("active") is not False:
                # Exact name first; a username only when no one is called that.
                self.by_key.setdefault(key(name), self.by_id[uid])
        for u in users or ():
            uid, uname = _s(u.get("id")), _s(u.get("username"))
            if uid in self.by_id and uname and u.get("active") is not False:
                self.by_key.setdefault(key(uname), self.by_id[uid])
        self.aliases: dict = {}
        for k, ids in (aliases or {}).items():
            ids = [i for i in (ids if isinstance(ids, list) else [ids]) if _s(i)]
            self.aliases[key(k)] = [_s(i) for i in ids]

    def name_of(self, uid) -> str:
        p = self.by_id.get(_s(uid))
        return p["name"] if p else ""

    def person(self, uid) -> Optional[dict]:
        return self.by_id.get(_s(uid))

    def resolve(self, name) -> dict:
        """A typed name -> {"status": "ok" | "nobody" | "unknown", "people": [{id, name}], "unknown": [part, ...]}.

        "ok": every part is a person (one part: the owner; more: a team). "nobody": blank, or a confirmed alias for no
        one. "unknown": at least one part matches no account and no confirmed alias (left as typed)."""
        text = _s(name)
        if not text:
            return {"status": "nobody", "people": [], "unknown": []}
        whole = self.aliases.get(key(text))
        if whole is not None:
            people = [self.by_id[i] for i in whole if i in self.by_id]
            return {"status": "ok" if people else "nobody", "people": _dedupe(people), "unknown": []}
        hit = self.by_key.get(key(text))
        if hit:
            return {"status": "ok", "people": _dedupe([hit]), "unknown": []}
        people, unknown = [], []
        for p in parts(text):
            alias = self.aliases.get(key(p))
            if alias is not None:
                people += [self.by_id[i] for i in alias if i in self.by_id]
            elif self.by_key.get(key(p)):
                people.append(self.by_key[key(p)])
            else:
                unknown.append(p)
        if unknown:
            return {"status": "unknown", "people": _dedupe(people), "unknown": unknown}
        return {"status": "ok" if people else "nobody", "people": _dedupe(people), "unknown": []}


def _dedupe(people: list) -> list:
    seen, out = set(), []
    for p in people:
        if p["id"] not in seen:
            seen.add(p["id"])
            out.append({"id": p["id"], "name": p["name"]})
    return out


def even_split(n: int) -> list:
    """Equal whole-number shares adding up to 100, the first person taking the remainder (3 -> 34, 33, 33)."""
    if n <= 0:
        return []
    base = 100 // n
    return [base + (100 - base * n)] + [base] * (n - 1)


def team_from(people: list, pcts: Optional[list] = None) -> list:
    """[{id, name, pct}] for two or more people (the first is the owner); [] for one person or none."""
    if len(people) < 2:
        return []
    people = people[:MAX_TEAM]
    shares = pcts if pcts and len(pcts) == len(people) else even_split(len(people))
    return [{"id": p["id"], "name": p["name"], "pct": int(s)} for p, s in zip(people, shares)]


class TeamError(ValueError):
    pass


def clean_team(raw, owner: Optional[dict], staff: Staff, keep: Iterable[str] = ()) -> list:
    """A team credit list from a form: up to three active staff, whole percentages adding up to 100, the
    owner included (the form always sends the owner first). An empty list or one person only means no shared credit.
    `keep`: people already on the record's team, who may stay on it after their account is switched off (someone
    who left keeps their share of an old record)."""
    keep = {_s(k) for k in keep}
    if raw in (None, "", []):
        return []
    if not isinstance(raw, list):
        raise TeamError("Shared credit must be a list of people")
    out, seen = [], set()
    for row in raw:
        if not isinstance(row, dict):
            raise TeamError("Shared credit must be a list of people")
        uid = _s(row.get("id"))
        p = staff.person(uid)
        if not p or p["shared"] or not (p["active"] or uid in keep):
            raise TeamError("Shared credit: pick each person from the team list")
        if uid in seen:
            raise TeamError("Shared credit: each person once")
        seen.add(uid)
        try:
            pct = int(round(float(row.get("pct"))))
        except (TypeError, ValueError):
            raise TeamError("Shared credit: give each person a share")
        if pct < 1 or pct > 100:
            raise TeamError("Shared credit: each share is between 1% and 100%")
        out.append({"id": uid, "name": p["name"], "pct": pct})
    if len(out) == 1:
        return []
    if len(out) > MAX_TEAM:
        raise TeamError(f"Shared credit: up to {MAX_TEAM} people")
    if sum(r["pct"] for r in out) != 100:
        raise TeamError("Shared credit: the shares must add up to 100%")
    if owner and owner.get("id") and owner["id"] not in seen:
        raise TeamError("Shared credit: include the person handling it")
    if owner and owner.get("id"):
        out.sort(key=lambda r: r["id"] != owner["id"])      # owner first
    return out


def credits(row: dict, name_field: str, id_field: str, staff: Optional[Staff] = None) -> list:
    """Who a record counts for on the scorecard: [(identity key, display name, share 0-1)].

    A team credit list wins (each member, their share); else the owner by id (shown under the account's current
    name), else the typed name resolved through the confirmed aliases, else the typed name as it is ("Unassigned" when
    blank). Identity keys: "u:<id>" for an account, "n:<name key>" for a name with no account."""
    team = row.get("team_credit") or []
    if isinstance(team, list) and len(team) >= 2:
        out = []
        for t in team:
            if not isinstance(t, dict) or not _s(t.get("id")):
                continue
            name = (staff.name_of(t["id"]) if staff else "") or _s(t.get("name"))
            try:
                share = max(0.0, float(t.get("pct") or 0)) / 100
            except (TypeError, ValueError):
                share = 0.0
            out.append((f"u:{_s(t['id'])}", name or UNASSIGNED, share))
        if out:
            return out
    uid = _s(row.get(id_field)) if id_field else ""
    if uid and staff and staff.person(uid):
        return [(f"u:{uid}", staff.name_of(uid), 1.0)]
    typed = _s(row.get(name_field))
    if staff and typed:
        r = staff.resolve(typed)
        if r["status"] == "ok":
            people = r["people"]
            if len(people) == 1:
                return [(f"u:{people[0]['id']}", people[0]["name"], 1.0)]
            shares = even_split(len(people[:MAX_TEAM]))
            return [(f"u:{p['id']}", p["name"], s / 100) for p, s in zip(people[:MAX_TEAM], shares)]
        if r["status"] == "nobody":
            return [(f"n:{key(UNASSIGNED)}", UNASSIGNED, 1.0)]
    if uid and not typed:
        return [(f"u:{uid}", uid, 1.0)]
    if not typed:
        return [(f"n:{key(UNASSIGNED)}", UNASSIGNED, 1.0)]
    return [(f"n:{key(typed)}", typed, 1.0)]


def plan_record(row: dict, coll: str, staff: Staff) -> Optional[dict]:
    """The change the confirmed mapping makes to one record: {"$set": {...}} or None when nothing changes. Used by the
    migration; never touches a record whose owner is already a linked account with no team, or one whose typed name is
    still unknown (reported instead)."""
    name_f, id_f = OWNER_FIELDS[coll]
    typed = _s(row.get(name_f))
    uid = _s(row.get(id_f))
    if uid and staff.person(uid) and not row.get("team_credit"):
        canon = staff.name_of(uid)
        return {"$set": {name_f: canon}} if canon != typed else None
    if row.get("team_credit"):
        return None                                   # already shared by hand: left as it is
    r = staff.resolve(typed)
    if r["status"] == "unknown":
        return None
    if r["status"] == "nobody":
        if not typed and not uid:
            return None
        return {"$set": {name_f: "", id_f: "", "owner_was": typed}}
    people = r["people"]
    owner = people[0]
    change = {name_f: owner["name"], id_f: owner["id"]}
    team = team_from(people)
    if team:
        change["team_credit"] = team
    if typed != owner["name"] or team:
        change["owner_was"] = typed
    if all(_s(row.get(k)) == _s(v) for k, v in change.items() if k not in ("team_credit", "owner_was")) and not team:
        return None
    return {"$set": change}


class OwnerError(ValueError):
    pass


PICK_FROM_LIST = "Pick the person handling it from the team list"


def shape_owner(coll: str, doc: dict, existing: Optional[dict], staff: Staff, strict: bool = False) -> None:
    """Before a walk-in, lead, quotation or order is saved: put the person handling it right, in place.

    - A confirmed old spelling ("G.K" -> Ganesh Kumar) or a joint entry whose people are all known ("Rooth/Gk") is
      saved as the account's name and id; a joint entry also gets `team_credit`, shared evenly.
    - A confirmed alias for nobody ("#NAME?") is saved blank (Unassigned).
    - A `team_credit` list sent by the form is checked (clean_team); the owner must be in it.
    - When the owner changes and the stored team doesn't include the new owner, the team is dropped.
    - Anything else typed is left as it is, unless the company has turned strict names on, when a new name that is
      no staff account is refused (a name the record already had may be saved again unchanged).

    Raises OwnerError / TeamError with a message for the form."""
    if coll not in OWNER_FIELDS:
        return
    name_f, id_f = OWNER_FIELDS[coll]
    existing = existing or {}
    # A form resends the whole record: a team equal to the stored one is not a change (an empty one on a new record
    # is no team at all).
    sent_team = "team_credit" in doc and _team_ids(doc.get("team_credit")) != _team_ids(existing.get("team_credit"))
    if "team_credit" in doc and not sent_team:
        doc.pop("team_credit")
    if name_f not in doc and not sent_team:
        return
    owner = None
    if name_f in doc:
        typed = _s(doc.get(name_f))
        picked = staff.person(doc.get(id_f))
        if picked and key(picked["name"]) == key(typed):
            owner = {"id": picked["id"], "name": picked["name"]}
        elif typed:
            r = staff.resolve(typed)
            mapped = staff.aliases.get(key(typed)) is not None or len(parts(typed)) > 1
            if r["status"] == "ok":
                people = r["people"]
                owner = people[0]
                if mapped:
                    doc[name_f], doc[id_f] = owner["name"], owner["id"]
                    if len(people) > 1 and not sent_team:
                        doc["team_credit"] = team_from(people)
            elif r["status"] == "nobody":
                doc[name_f], doc[id_f] = "", ""
            elif strict and key(typed) != key(existing.get(name_f)):
                raise OwnerError(PICK_FROM_LIST)
    else:
        uid = _s(existing.get(id_f))
        owner = {"id": uid, "name": staff.name_of(uid)} if staff.person(uid) else None
    if sent_team:
        if doc.get("team_credit") and not owner:
            raise OwnerError(PICK_FROM_LIST)
        doc["team_credit"] = clean_team(doc.get("team_credit"), owner, staff,
                                        keep=[i for i, _ in _team_ids(existing.get("team_credit"))])
    elif name_f in doc and "team_credit" not in doc:
        stored = existing.get("team_credit") or []
        ids = {_s(t.get("id")) for t in stored if isinstance(t, dict)}
        if stored and (not owner or owner["id"] not in ids):
            doc["team_credit"] = []


def _team_ids(team) -> list:
    """A team list compared by who and how much: [(id, pct), ...]."""
    if not isinstance(team, list):
        return [] if team in (None, "") else [("?", str(team))]
    return [(_s(t.get("id")), _s(t.get("pct"))) if isinstance(t, dict) else ("?", str(t)) for t in team]
