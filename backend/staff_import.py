"""Staff import: the "Employee Data" sheet -> staff profiles and Roles. Rules only, no database.

The sheet MADIO keeps has two lists on one page:
  1. the main table (SL.NO, Name, Designation, DOB, Documents Submitted, Date Of Joining, Blood Group);
  2. below it, a second list of Name / Designation / Id Numbers (MF2412007: MF, year, month, running number),
     ending with a "HELPERS PAST DATA" block.
The two are not spelt the same way ("Rooth Vallori" / "Vallori Rooth", "Sales Executive" / "Sales Executives"),
so people are joined by name AND designation AND, when both are known, the month in the ID against the joining
month. Whatever cannot be joined with confidence is left apart and flagged: nothing is ever guessed.

Helpers are never read into the result (not even by name): only a count is kept. Dates the sheet does not have
are left blank, never worked out from an ID.

server.py's "Staff import" block does the reading of accounts and Roles, and the writing. See docs/STAFF_IMPORT.md.
"""
from __future__ import annotations

import copy
import io
import re

import role_access
import zipfile
from datetime import date, datetime
from typing import Iterable, Optional

MAX_ROWS = 2000
MAX_UNZIPPED = 30 * 1024 * 1024

HELPER = "Helper"

# What each way of writing a designation means. Keys are lower case, no punctuation.
_DESIGNATIONS = {
    "manager": "Manager",
    "sales executive": "Sales Executive", "sales executives": "Sales Executive",
    "sales person": "Sales Executive", "salesperson": "Sales Executive",
    "finance executive": "Finance Executive",
    "accountant": "Accountant", "accounts executive": "Accountant",
    "receptionist": "Receptionist",
    "associate": "Associate",
    "watchman": "Watchman", "watchmen": "Watchman", "watch man": "Watchman", "security": "Watchman",
    "helper": HELPER, "helpers": HELPER,
}
# Designations that are one job for matching: the main table says Finance Executive where the ID list says Accountant.
_FAMILY = {"Finance Executive": "finance", "Accountant": "finance"}

# The Role each designation gets. A Role of the same name is made if the company has none; one it already has is
# used as it is (its permissions are never rewritten). "from" copies one of the standard Roles in server.DEFAULT_ROLES.
ROLE_FOR = {
    "Manager": {"from": "Sales Manager"},
    "Sales Executive": {"from": "Salesperson"},
    "Finance Executive": {"from": "Accounts"},
    "Accountant": {"from": "Accounts"},
    "Receptionist": {"own": [
        ("visitors", "view create edit", "all"), ("calls", "view create edit", "own"),
        ("tasks", "view create edit", "own"), ("leads", "view", "own")]},
    "Associate": {"own": [
        ("leads", "view create edit", "own"), ("visitors", "view create edit", "own"),
        ("customers", "view", "own"), ("tasks", "view create edit", "own"), ("calls", "view create edit", "own")]},
    "Watchman": {"own": []},          # nothing in the CRM: a Role by name, so the person is recorded with one
}
# Designations that do not get a login unless the admin ticks it: nothing for them to open in the CRM.
NO_LOGIN_BY_DEFAULT = {"Watchman"}

_ACTIONS = ("view", "create", "edit", "delete", "approve", "export")
_ID_RE = re.compile(r"^[A-Z]{1,4}\d{5,10}$")
_ID_MONTH_RE = re.compile(r"^[A-Z]{1,4}(\d{2})(\d{2})\d+$")


class SheetError(ValueError):
    """The file can't be read as the Employee Data sheet; the message is fit to show."""


# ── small readers ──────────────────────────────────────────────────────────
def _text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.sub(r"\s+", " ", str(v)).strip()


def _plain(v) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", _text(v).lower()).strip()


def canonical_designation(raw) -> str:
    """The designation as the CRM spells it, or the sheet's own words tidied if it is not one it knows."""
    key = re.sub(r"\s+", " ", _plain(raw))
    return _DESIGNATIONS.get(key) or " ".join(w.capitalize() for w in key.split())


def clean_date(v, label: str, warnings: Optional[list] = None, who: str = "") -> str:
    """ISO date from a sheet cell or typed text; "" when blank or unreadable (with a warning when one is asked for)."""
    if v is None or _text(v) == "":
        return ""
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    s = _text(v)
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y", "%d-%b-%Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    if warnings is not None:
        warnings.append(f"{who or 'A row'}: {label} “{s}” isn't a date I can read, so it was left blank.")
    return ""


def clean_blood_group(v, warnings: Optional[list] = None, who: str = "") -> str:
    """A+ / A- / B+ / B- / AB+ / AB- / O+ / O-. The sheet writes "B Postive", "A Positive"."""
    raw = _text(v)
    if not raw:
        return ""
    low = raw.lower()
    group = re.match(r"^(ab|a|b|o)\b", low)
    sign = "+" if re.search(r"\+|pos", low) else ("-" if re.search(r"-|neg", low) else "")
    if group and sign:
        return group.group(1).upper() + sign
    if warnings is not None:
        warnings.append(f"{who or 'A row'}: blood group “{raw}” isn't one I recognise, so it was left blank.")
    return ""


def clean_employee_id(v, warnings: Optional[list] = None, who: str = "") -> str:
    s = re.sub(r"\s+", "", _text(v)).upper()
    if not s:
        return ""
    if _ID_RE.match(s):
        return s
    if warnings is not None:
        warnings.append(f"{who or 'A row'}: employee ID “{_text(v)}” isn't in the usual form (like MF2412007), so it was left out.")
    return ""


def _documents(v) -> list:
    return [d for d in (x.strip() for x in re.split(r"[,/&;]| and ", _text(v), flags=re.I)) if d][:10]


def _id_month(emp_id: str):
    m = _ID_MONTH_RE.match(emp_id or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def _tokens(name) -> frozenset:
    return frozenset(t for t in _plain(name).split() if t)


def _family(designation: str) -> str:
    return _FAMILY.get(designation, designation)


# ── reading the workbook ───────────────────────────────────────────────────
def _rows(raw: bytes) -> list:
    import openpyxl
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
                raise SheetError("That spreadsheet is too large to read.")
        wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True)
    except SheetError:
        raise
    except Exception as e:
        raise SheetError("This Excel file can't be opened. Save it again as .xlsx and try once more.") from e
    best = None
    for ws in wb.worksheets:
        rows = [list(r) for r in ws.iter_rows(max_row=MAX_ROWS, values_only=True)]
        filled = sum(1 for r in rows for c in r if _text(c))
        if best is None or filled > best[0]:
            best = (filled, rows)
    return best[1] if best else []


def _columns(row: list, wanted: dict) -> dict:
    """Column index for each wanted field, from a heading row. `wanted` maps field -> words any of which name it."""
    found = {}
    for i, cell in enumerate(row):
        h = _plain(cell)
        for field, words in wanted.items():
            if field not in found and h and any(h == w or h.startswith(w) for w in words):
                found[field] = i
    return found


_MAIN_COLS = {"name": ("name",), "designation": ("designation",), "birth": ("dob", "date of birth"),
              "docs": ("documents",), "joined": ("date of joining", "doj", "joining"), "blood": ("blood",)}
_ID_COLS = {"name": ("name",), "designation": ("designation",), "emp_id": ("id number", "id no", "employee id", "emp id")}


def read_workbook(raw: bytes) -> dict:
    """{"people": [...], "helpers_skipped": n, "warnings": [...]}: every non-helper in the sheet, the two lists joined."""
    rows = _rows(raw)
    main_head = next((i for i, r in enumerate(rows)
                      if {"name", "designation"} <= {_plain(c) for c in r} and any("join" in _plain(c) for c in r)), None)
    if main_head is None:
        raise SheetError("This doesn't look like the Employee Data sheet: I can't find the heading row "
                         "(Name, Designation, DOB, Date Of Joining).")
    warnings: list = []
    helpers = 0
    cols = _columns(rows[main_head], _MAIN_COLS)
    main, ids = [], []

    def cell(r, field):
        i = cols.get(field)
        return r[i] if i is not None and i < len(r) else None

    id_head = None
    for i in range(main_head + 1, len(rows)):
        if any("id number" in _plain(c) for c in rows[i]):
            id_head = i
            break
    for r in rows[main_head + 1: id_head if id_head is not None else len(rows)]:
        name = _text(cell(r, "name"))
        if not name:
            continue
        designation = canonical_designation(cell(r, "designation"))
        if designation == HELPER:
            helpers += 1
            continue
        p = {"name": name, "designation": designation, "source": "sheet", "warnings": []}
        p["birth_date"] = clean_date(cell(r, "birth"), "date of birth", warnings, name)
        p["joining_date"] = clean_date(cell(r, "joined"), "joining date", warnings, name)
        p["blood_group"] = clean_blood_group(cell(r, "blood"), warnings, name)
        p["documents"] = _documents(cell(r, "docs"))
        p["employee_id"] = ""
        main.append(p)
    if id_head is not None:
        icols = _columns(rows[id_head], _ID_COLS)
        past = False
        for r in rows[id_head + 1:]:
            filled = [_plain(c) for c in r if _text(c)]
            if len(filled) == 1 and "past" in filled[0] and "helper" in filled[0]:
                # "HELPERS PAST DATA", on a line of its own: everything below is former helpers
                past = True
                continue
            name = _text(r[icols["name"]]) if "name" in icols and icols["name"] < len(r) else ""
            if not name:
                continue
            designation = canonical_designation(r[icols["designation"]] if "designation" in icols and icols["designation"] < len(r) else "")
            if past or designation == HELPER:
                helpers += 1
                continue
            emp = clean_employee_id(r[icols["emp_id"]] if "emp_id" in icols and icols["emp_id"] < len(r) else "", warnings, name)
            ids.append({"name": name, "designation": designation, "employee_id": emp})
    people, leftovers = _join(main, ids, warnings)
    for row in leftovers:
        people.append({"name": row["name"], "designation": row["designation"], "employee_id": row["employee_id"],
                       "birth_date": "", "joining_date": "", "blood_group": "", "documents": [],
                       "source": "ID list", "warnings": []})
    _check_duplicates(people)
    return {"people": people, "helpers_skipped": helpers, "warnings": warnings}


def _join(main: list, ids: list, warnings: list) -> tuple:
    """Give each main-table person the ID that is theirs. Returns (people, ID rows nobody claimed)."""
    taken: set = set()
    for p in main:
        here = _tokens(p["name"])
        close = [i for i, row in enumerate(ids) if i not in taken and row["employee_id"]
                 and _compatible_name(here, _tokens(row["name"]))
                 and _compatible_job(p["designation"], row["designation"])]
        if p["joining_date"]:
            month = (int(p["joining_date"][2:4]), int(p["joining_date"][5:7]))
            agreeing = [i for i in close if _id_month(ids[i]["employee_id"]) == month]
            if close and not agreeing:
                p["warnings"].append(f"The ID list has {', '.join(ids[i]['employee_id'] for i in close)} for this name, "
                                     "but its month doesn't match the joining date, so no ID was attached.")
                continue
            close = agreeing
        if len(close) > 1:
            exact = [i for i in close if _tokens(ids[i]["name"]) == here]
            close = exact if len(exact) == 1 else close
        if len(close) == 1:
            taken.add(close[0])
            p["employee_id"] = ids[close[0]]["employee_id"]
        elif len(close) > 1:
            p["warnings"].append("More than one entry in the ID list could be this person, so no ID was attached.")
    return main, [row for i, row in enumerate(ids) if i not in taken and not _claimed_by_name(row, main)]


def _claimed_by_name(row: dict, main: list) -> bool:
    """An ID-list entry already represented by a main-table person with the same ID (not re-added)."""
    return bool(row["employee_id"]) and any(p["employee_id"] == row["employee_id"] for p in main)


def _compatible_name(a: frozenset, b: frozenset) -> bool:
    return bool(a) and bool(b) and (a == b or a <= b or b <= a)


def _compatible_job(a: str, b: str) -> bool:
    return not a or not b or _family(a) == _family(b)


def _check_duplicates(people: list) -> None:
    seen: dict = {}
    for p in people:
        eid = p.get("employee_id")
        if eid:
            seen.setdefault(eid, []).append(p)
    for eid, group in seen.items():
        if len(group) > 1:
            for p in group:
                p["warnings"].append(f"The employee ID {eid} appears for more than one person.")


# ── a person typed in by hand, or sent back from the preview ───────────────
def clean_person(raw: dict, source: str = "added by hand") -> dict:
    """A person from typed or posted fields, checked the way the sheet's are. Raises SheetError with a plain message."""
    name = re.sub(r"\s+", " ", _text(raw.get("name")))[:120]
    if not name:
        raise SheetError("Every person needs a name.")
    designation = canonical_designation(raw.get("designation"))
    if not designation:
        raise SheetError(f"{name}: say what their designation is.")
    if designation == HELPER:
        raise SheetError(f"{name}: helpers are not imported.")
    warnings: list = []
    person = {
        "name": name, "designation": designation, "source": source, "warnings": [],
        "employee_id": clean_employee_id(raw.get("employee_id"), warnings, name),
        "birth_date": clean_date(raw.get("birth_date"), "date of birth", warnings, name),
        "joining_date": clean_date(raw.get("joining_date"), "joining date", warnings, name),
        "blood_group": clean_blood_group(raw.get("blood_group"), warnings, name),
        "documents": [d[:40] for d in (raw.get("documents") or [])][:10] if isinstance(raw.get("documents"), list) else [],
    }
    for field, label in (("employee_id", "employee ID"), ("birth_date", "date of birth"),
                         ("joining_date", "joining date"), ("blood_group", "blood group")):
        if _text(raw.get(field)) and not person[field]:
            raise SheetError(f"{name}: the {label} “{_text(raw.get(field))}” can't be read.")
    return person


# ── Roles ──────────────────────────────────────────────────────────────────
def role_permissions(designation: str, default_roles: Iterable[dict]) -> Optional[list]:
    """The permission rows a new Role for this designation starts with, or None when there is no Role for it."""
    spec = ROLE_FOR.get(designation)
    if spec is None:
        return None
    if "from" in spec:
        source = next((r for r in default_roles if r["name"] == spec["from"]), None)
        return _sales_open(designation, copy.deepcopy(source["permissions"]) if source else [])
    out = []
    for module, actions, scope in spec["own"]:
        row = {"module": module, **{a: a in actions.split() for a in _ACTIONS}, "scope": scope}
        out.append(row)
    return _sales_open(designation, out)


def _sales_open(designation: str, perms: Optional[list]) -> Optional[list]:
    """The sales designations' Roles are made open from the start: everyone's records in the sales modules, plus Stock
    (view), Catalogues and the WhatsApp Inbox (role_access.py, docs/ROLE_ACCESS.md)."""
    if perms is None or designation not in ("Manager", "Sales Executive", "Associate"):
        return perms
    return role_access.open_up({"name": designation, "permissions": perms})[0]


# ── matching people to accounts, and planning ──────────────────────────────
def match_accounts(people: list, users: list) -> list:
    """For each person: the staff account that is theirs, if any. `users` are real people's accounts only.
    status: match (same employee ID, or same name) · likely (one account whose name is part of theirs or the
    reverse) · ambiguous (several, or one account claimed by two people) · none."""
    by_eid = {(u.get("employee") or {}).get("employee_id"): u for u in users if (u.get("employee") or {}).get("employee_id")}
    out = []
    for p in people:
        here = _tokens(p["name"])
        hit = by_eid.get(p.get("employee_id")) if p.get("employee_id") else None
        if hit:
            out.append({"status": "match", "users": [hit]})
            continue
        exact = [u for u in users if _tokens(u.get("name")) == here]
        if len(exact) == 1:
            out.append({"status": "match", "users": exact})
            continue
        if len(exact) > 1:
            out.append({"status": "ambiguous", "users": exact})
            continue
        part = [u for u in users if _compatible_name(here, _tokens(u.get("name")))]
        out.append({"status": "likely" if len(part) == 1 else ("ambiguous" if part else "none"), "users": part})
    claims: dict = {}
    for m in out:
        if m["status"] in ("match", "likely"):
            claims.setdefault(m["users"][0]["id"], []).append(m)
    for group in claims.values():
        if len(group) > 1:
            for m in group:
                m["status"] = "ambiguous"
    return out


def build_plan(people: list, users: list, roles: list) -> list:
    """The preview rows: each person, their account, and what saving would do, with defaults a careful admin would
    choose. Nothing is decided here that the screen can't show and change."""
    role_by_name = {_plain(r.get("name")): r for r in roles}
    role_by_id = {r["id"]: r for r in roles}
    matches = match_accounts(people, users)
    rows = []
    for p, m in zip(people, matches):
        account = m["users"][0] if m["status"] in ("match", "likely") else None
        wanted = role_by_name.get(_plain(p["designation"])) if p["designation"] in ROLE_FOR else None
        has_role_spec = p["designation"] in ROLE_FOR
        current = role_by_id.get(account.get("role_id")) if account else None
        is_admin = bool(account and account.get("role") == "admin")
        if not has_role_spec:
            role_change = "no role for this designation"
        elif is_admin:
            role_change = "admin"
        elif account is None:
            role_change = "new"
        elif not account.get("role_id") or current is None:
            role_change = "assign"
        elif wanted and current["id"] == wanted["id"]:
            role_change = "same"
        else:
            role_change = "change"
        rows.append({
            **p,
            "account": {"status": m["status"],
                        "user_id": account["id"] if account else "",
                        "name": account.get("name", "") if account else "",
                        "username": account.get("username", "") if account else "",
                        "candidates": [u.get("name", "") for u in m["users"]] if m["status"] == "ambiguous" else []},
            "role": {"name": p["designation"] if has_role_spec else "", "exists": bool(wanted),
                     "current": current.get("name") if current else "", "change": role_change},
            "defaults": {
                "apply": m["status"] == "match",
                "set_role": role_change in ("assign", "same"),
                "create_login": m["status"] == "none" and has_role_spec and p["designation"] not in NO_LOGIN_BY_DEFAULT,
            },
        })
    return rows


def username_base(name: str) -> str:
    """first.last (or first), letters only."""
    parts = [re.sub(r"[^a-z]", "", t) for t in _plain(name).split()]
    parts = [t for t in parts if t]
    return ".".join([parts[0], parts[-1]]) if len(parts) > 1 else (parts[0] if parts else "staff")


def username_for(name: str, taken: set) -> str:
    """username_base made unique against `taken`."""
    base = username_base(name)
    candidate, n = base, 1
    while candidate in taken:
        n += 1
        candidate = f"{base}{n}"
    return candidate
