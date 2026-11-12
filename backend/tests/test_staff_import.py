"""Staff import (staff_import.py + the "Staff import" block in server.py): the Employee Data sheet becomes staff
profiles and Roles. The workbook here has the real sheet's layout and quirks (a swapped name order, "Sales
Executives", "Finance Executive" against "Accountant", a row with no serial number, a second list of ID numbers with
a "HELPERS PAST DATA" block, two people called Devi) with made-up "ZZ" people: no real staff data is used."""
import asyncio
import io
import json
import sys
from datetime import datetime
from pathlib import Path

import openpyxl
import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient
from starlette.datastructures import UploadFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth as auth_mod  # noqa: E402
import role_access as ra  # noqa: E402
import server  # noqa: E402
import staff_import as si  # noqa: E402
from models import StaffImportApply, StaffImportRow  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "ZZ Admin", "role": "admin"}
OTHER = {"id": "u9", "tenant_id": "globex", "name": "ZZ Other Admin", "role": "admin"}
REP = {"id": "u7", "tenant_id": "acme", "name": "ZZ Rep", "role": "user", "role_id": ""}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["staff_import"])


def run(c):
    return asyncio.run(c)


def d(y, m, day):
    return datetime(y, m, day)


def workbook(extra_main=(), extra_ids=()) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Employee Data"])
    ws.append(["SL.NO", "Name", None, "Designation", "DOB", "Documents Submitted", "Date Of Joining", "Blood Group"])
    ws.append([1, "ZZ Anil Mehra", None, "Manager", d(1990, 6, 30), "Resume", d(2024, 12, 8), "B Postive"])
    ws.append([2, "ZZ Bina Rao", None, "Sales Executive", d(1991, 1, 22), "Resume", d(2025, 3, 1), "B Postive"])
    ws.append([3, "ZZ Chitra Nair", None, "Finance Executive", d(2001, 8, 26), "Resume", d(2024, 10, 6), "A Positive"])
    ws.append([4, "ZZ Helper One", None, "Helper", d(1983, 1, 1), "Aadhar", d(2025, 2, 1), None])
    ws.append([None, "ZZ Devi", None, "Receptionist", d(2002, 7, 26), "Aadhar", d(2026, 5, 13), None])
    ws.append([5, "zz eesha", None, "Accountant", d(2004, 2, 6), "Aadhar", d(2026, 10, 31), "B Postive"])
    for row in extra_main:
        ws.append(row)
    ws.append([None] * 8)
    ws.append([None, "Name", "Designation", "Id Numbers"])
    ws.append([None, "ZZ Mehra Anil", "Manager", "MF2412007"])
    ws.append([None, "ZZ Helper One", "Helper", "MF2409004"])
    ws.append([None, "ZZ Chitra Nair", "Accountant", "MF2410005"])
    ws.append([None, "ZZ Bina Rao", "Sales Executives", "MF2503009"])
    ws.append([None, "ZZ Devi Kumari", "Receptionist", "MF2605013"])
    ws.append([None, "ZZ Fatima Khan", "Sales Executives", "MF2606014"])
    ws.append([None, "ZZ Devi", "Receptionist", "MF2610017"])
    ws.append([None, "zz Eesha", "Accountant", "MF2610018"])
    ws.append([None, "ZZ Guard Singh", "Watchmen", "MF2404001"])
    for row in extra_ids:
        ws.append(row)
    ws.append([None] * 4)
    ws.append([None, "HELPERS  PAST DATA"])
    ws.append([None, "ZZ Past Helper", "Helper", "MF2604011"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def upload(raw: bytes, name="Employee_Data.xlsx") -> UploadFile:
    return UploadFile(file=io.BytesIO(raw), filename=name)


def by_name(rows, name):
    return next(r for r in rows if r["name"] == name)


# ── reading the sheet ──────────────────────────────────────────────────────
def test_the_two_lists_are_joined_and_helpers_never_come_through():
    read = si.read_workbook(workbook())
    people = read["people"]
    assert len(people) == 8 and read["helpers_skipped"] == 3
    text = json.dumps(read)
    assert "Helper One" not in text and "Past Helper" not in text and "MF2409004" not in text and "MF2604011" not in text
    anil = by_name(people, "ZZ Anil Mehra")                       # the ID list writes the name the other way round
    assert (anil["designation"], anil["employee_id"], anil["joining_date"], anil["birth_date"], anil["blood_group"]) == \
        ("Manager", "MF2412007", "2024-12-08", "1990-06-30", "B+")
    assert anil["documents"] == ["Resume"] and anil["source"] == "sheet"
    assert by_name(people, "ZZ Bina Rao")["employee_id"] == "MF2503009"          # "Sales Executives"
    chitra = by_name(people, "ZZ Chitra Nair")
    assert chitra["designation"] == "Finance Executive" and chitra["employee_id"] == "MF2410005"   # the ID list says Accountant
    assert chitra["blood_group"] == "A+"
    assert by_name(people, "zz eesha")["employee_id"] == "MF2610018"
    assert by_name(people, "zz eesha")["joining_date"] == "2026-10-31"


def test_two_people_with_one_name_are_told_apart_by_the_month_in_their_id():
    people = si.read_workbook(workbook())["people"]
    devi = by_name(people, "ZZ Devi")                              # joined May 2026: MF2605013, not MF2610017
    assert devi["employee_id"] == "MF2605013" and devi["source"] == "sheet" and devi["warnings"] == []
    other = next(p for p in people if p["employee_id"] == "MF2610017")
    assert other["name"] == "ZZ Devi" and other["source"] == "ID list"
    assert other["birth_date"] == other["joining_date"] == other["blood_group"] == ""   # never worked out from the ID


def test_the_people_only_the_id_list_has_come_through_with_their_id_and_designation():
    people = si.read_workbook(workbook())["people"]
    only_ids = {p["name"]: (p["designation"], p["employee_id"]) for p in people if p["source"] == "ID list"}
    assert only_ids == {"ZZ Fatima Khan": ("Sales Executive", "MF2606014"), "ZZ Devi": ("Receptionist", "MF2610017"),
                        "ZZ Guard Singh": ("Watchman", "MF2404001")}


def test_an_id_whose_month_disagrees_with_the_joining_date_is_not_attached():
    raw = workbook(extra_main=[[9, "ZZ Gopal Iyer", None, "Manager", d(1980, 1, 1), "Resume", d(2025, 6, 2), None]],
                   extra_ids=[[None, "ZZ Gopal Iyer", "Manager", "MF2501099"]])
    gopal = by_name(si.read_workbook(raw)["people"], "ZZ Gopal Iyer")
    assert gopal["employee_id"] == "" and "month doesn't match" in gopal["warnings"][0]
    # ...and that ID is not handed to someone else: it comes through on its own, flagged as a duplicate name.
    assert any(p["employee_id"] == "MF2501099" for p in si.read_workbook(raw)["people"])


def test_an_unreadable_date_or_blood_group_is_blank_with_a_warning_not_an_invented_value():
    raw = workbook(extra_main=[[9, "ZZ Hari Om", None, "Manager", "31 Feb 1990", "Resume", d(2025, 6, 2), "Q+"]])
    read = si.read_workbook(raw)
    hari = by_name(read["people"], "ZZ Hari Om")
    assert hari["birth_date"] == "" and hari["blood_group"] == ""
    assert any("date of birth" in w for w in read["warnings"]) and any("blood group" in w for w in read["warnings"])


def test_a_file_that_is_not_the_sheet_is_refused_in_plain_words():
    wb = openpyxl.Workbook()
    wb.active.append(["Item", "Qty"])
    buf = io.BytesIO()
    wb.save(buf)
    with pytest.raises(si.SheetError, match="Employee Data sheet"):
        si.read_workbook(buf.getvalue())
    with pytest.raises(si.SheetError, match="can't be opened"):
        si.read_workbook(b"not an excel file")


def test_blood_groups_designations_and_dates_are_tidied():
    assert [si.clean_blood_group(v) for v in ("B Postive", "A Positive", "AB-", "o+", "B+ve", "", "xx")] == \
        ["B+", "A+", "AB-", "O+", "B+", "", ""]
    assert [si.canonical_designation(v) for v in ("Sales Executives", "Watchmen", "helper", "Finance  Executive")] == \
        ["Sales Executive", "Watchman", "Helper", "Finance Executive"]
    assert si.clean_date("04/11/2026", "x") == "2026-11-04" and si.clean_date("4 Nov 2026", "x") == "2026-11-04"
    assert si.clean_date("", "x") == ""


# ── a person typed in by hand ──────────────────────────────────────────────
def test_a_person_added_by_hand_is_checked_like_the_sheet():
    p = si.clean_person({"name": "  ZZ Ishaan  Moon ", "designation": "sales executive", "joining_date": "2026-11-04"})
    assert (p["name"], p["designation"], p["joining_date"], p["source"]) == ("ZZ Ishaan Moon", "Sales Executive", "2026-11-04", "added by hand")
    for bad, msg in (({"designation": "Manager"}, "name"), ({"name": "ZZ A"}, "designation"),
                     ({"name": "ZZ A", "designation": "Helper"}, "helpers"),
                     ({"name": "ZZ A", "designation": "Manager", "joining_date": "soon"}, "joining date"),
                     ({"name": "ZZ A", "designation": "Manager", "employee_id": "12"}, "employee ID")):
        with pytest.raises(si.SheetError, match=msg):
            si.clean_person(bad)


# ── matching people to accounts ────────────────────────────────────────────
def test_accounts_match_by_id_then_exact_name_and_only_likely_for_a_part_of_a_name():
    people = [{"name": "ZZ Anil Mehra", "employee_id": "MF2412007", "designation": "Manager"},
              {"name": "ZZ Bina Rao", "employee_id": "", "designation": "Sales Executive"},
              {"name": "ZZ Chitra Nair", "employee_id": "", "designation": "Accountant"},
              {"name": "ZZ Devi Kumari", "employee_id": "", "designation": "Receptionist"},
              {"name": "ZZ Nobody Here", "employee_id": "", "designation": "Manager"}]
    users = [{"id": "a", "name": "Someone else", "employee": {"employee_id": "MF2412007"}},   # by the ID saved earlier
             {"id": "b", "name": "zz bina RAO"},                                              # same name
             {"id": "c1", "name": "Chitra"}, {"id": "c2", "name": "Nair"},                    # two partial matches
             {"id": "d", "name": "ZZ Devi"}]                                                  # part of the name
    got = [(m["status"], [u["id"] for u in m["users"]]) for m in si.match_accounts(people, users)]
    assert got == [("match", ["a"]), ("match", ["b"]), ("ambiguous", ["c1", "c2"]), ("likely", ["d"]), ("none", [])]


def test_one_account_is_never_claimed_by_two_people():
    people = [{"name": "ZZ Devi", "employee_id": "MF2605013", "designation": "Receptionist"},
              {"name": "ZZ Devi", "employee_id": "MF2610017", "designation": "Receptionist"}]
    got = si.match_accounts(people, [{"id": "d", "name": "ZZ Devi"}])
    assert [m["status"] for m in got] == ["ambiguous", "ambiguous"]


def test_the_plan_defaults_are_the_careful_ones():
    people = [{"name": n, "employee_id": "", "designation": dg} for n, dg in (
        ("ZZ Anil Mehra", "Manager"), ("ZZ Bina Rao", "Sales Executive"), ("ZZ Chitra Nair", "Accountant"),
        ("ZZ Guard Singh", "Watchman"), ("ZZ Kavya Das", "Receptionist"), ("ZZ Pia Rao", "Plumber"))]
    users = [{"id": "m", "name": "ZZ Anil Mehra", "role_id": "r-manager"},          # already has the right Role
             {"id": "s", "name": "ZZ Bina Rao", "role_id": "r-old"},                 # has a different one
             {"id": "c", "name": "ZZ Chitra Nair", "role_id": ""}]                   # has none
    roles = [{"id": "r-manager", "name": "Manager"}, {"id": "r-old", "name": "Salesperson"}, {"id": "r-acc", "name": "Accountant"}]
    rows = {r["name"]: r for r in si.build_plan(people, users, roles)}
    assert rows["ZZ Anil Mehra"]["role"]["change"] == "same" and rows["ZZ Anil Mehra"]["defaults"] == \
        {"apply": True, "set_role": True, "create_login": False}
    bina = rows["ZZ Bina Rao"]
    assert bina["role"]["change"] == "change" and bina["role"]["current"] == "Salesperson"
    assert bina["defaults"]["apply"] is True and bina["defaults"]["set_role"] is False      # changing a Role must be ticked
    assert rows["ZZ Chitra Nair"]["role"]["change"] == "assign" and rows["ZZ Chitra Nair"]["defaults"]["set_role"] is True
    assert rows["ZZ Guard Singh"]["defaults"]["create_login"] is False                      # a watchman has nothing to open
    assert rows["ZZ Kavya Das"]["defaults"]["create_login"] is True and rows["ZZ Kavya Das"]["role"]["exists"] is False
    assert rows["ZZ Pia Rao"]["role"] == {"name": "", "exists": False, "current": "", "change": "no role for this designation"}
    assert rows["ZZ Pia Rao"]["defaults"]["create_login"] is False


def test_roles_start_from_the_closest_standard_role():
    manager = si.role_permissions("Manager", server.DEFAULT_ROLES)
    base = next(r for r in server.DEFAULT_ROLES if r["name"] == "Sales Manager")["permissions"]
    # The Sales Manager's grants, opened up for the sales team (role_access.py): everyone's records, plus Stock (view),
    # Catalogues and the WhatsApp Inbox; every grant it already had is kept.
    assert manager == ra.open_up({"name": "Manager", "permissions": base})[0]
    assert manager is not base                                                                  # a copy
    assert {p["module"] for p in manager} - {p["module"] for p in base} == {"inventory", "documents", "whatsapp"}
    assert si.role_permissions("Accountant", server.DEFAULT_ROLES) == si.role_permissions("Finance Executive", server.DEFAULT_ROLES)
    assert si.role_permissions("Watchman", server.DEFAULT_ROLES) == []
    reception = {p["module"]: p for p in si.role_permissions("Receptionist", server.DEFAULT_ROLES)}
    assert reception["visitors"]["scope"] == "all" and reception["visitors"]["create"] is True and reception["visitors"]["delete"] is False
    assert "sales" not in reception and "cashbook" not in reception
    assert si.role_permissions("Plumber", server.DEFAULT_ROLES) is None


# ── the routes ─────────────────────────────────────────────────────────────
async def _account(uid, name, tenant="acme", **extra):
    doc = {"id": uid, "username": name.lower().replace(" ", "."), "name": name, "role": "user", "role_id": "",
           "active": True, "tenant_id": tenant, "created_at": "2026-01-01", **extra}
    await server.db.users.insert_one(dict(doc))
    return doc


def test_preview_reads_the_sheet_and_the_person_added_by_hand_and_writes_nothing():
    async def go():
        await _account("a1", "ZZ Anil Mehra")
        extra = json.dumps([{"name": "ZZ Ishaan Moon", "designation": "Sales Executive", "joining_date": "2026-11-04"}])
        out = await server.staff_import_preview(file=upload(workbook()), extra=extra, user=ADMIN)
        assert len(out["rows"]) == 9 and out["helpers_skipped"] == 3
        ishaan = by_name(out["rows"], "ZZ Ishaan Moon")
        assert ishaan["joining_date"] == "2026-11-04" and ishaan["source"] == "added by hand"
        assert ishaan["account"]["status"] == "none" and ishaan["defaults"]["create_login"] is True
        anil = by_name(out["rows"], "ZZ Anil Mehra")
        assert anil["account"]["user_id"] == "a1" and anil["defaults"]["apply"] is True
        assert out["accounts"] == [{"id": "a1", "name": "ZZ Anil Mehra", "username": "zz.anil.mehra", "role": "", "admin": False}]
        assert out["roles_to_create"] == ["Accountant", "Finance Executive", "Manager", "Receptionist",
                                          "Sales Executive", "Watchman"]
        assert await server.db.roles.count_documents({}) == 0 and await server.db.users.count_documents({}) == 1
        assert "employee" not in await server.db.users.find_one({"id": "a1"})
        # by hand alone works too, and a duplicate of someone in the sheet is left out with a word about it
        solo = await server.staff_import_preview(file=None, extra=extra, user=ADMIN)
        assert [r["name"] for r in solo["rows"]] == ["ZZ Ishaan Moon"]
        dup = await server.staff_import_preview(file=upload(workbook()), extra=json.dumps(
            [{"name": "zz bina rao", "designation": "Sales Executive"}]), user=ADMIN)
        assert len(dup["rows"]) == 8 and any("already in the sheet" in w for w in dup["warnings"])
    run(go())


def test_preview_refuses_nothing_to_read_and_a_wrong_file():
    async def go():
        for kwargs, msg in (({"file": None, "extra": ""}, "Employee Data sheet, or add a person"),
                            ({"file": upload(b"junk"), "extra": ""}, "can't be opened"),
                            ({"file": None, "extra": "{not json"}, "added by hand"),
                            ({"file": None, "extra": json.dumps([{"name": "ZZ A"}])}, "designation")):
            with pytest.raises(HTTPException) as e:
                await server.staff_import_preview(user=ADMIN, **kwargs)
            assert e.value.status_code == 400 and msg in e.value.detail
    run(go())


def row(name, designation, **kw):
    return StaffImportRow(name=name, designation=designation, **kw)


def test_saving_updates_accounts_makes_roles_and_one_new_login_with_a_temporary_password():
    async def go():
        await server.db.roles.insert_one({"id": "r-sales", "tenant_id": "acme", "name": "sales executive", "active": True,
                                          "permissions": [{"module": "leads", "view": True, "scope": "own"}]})
        await _account("a1", "ZZ Anil Mehra")                                       # no Role yet
        await _account("a2", "ZZ Bina Rao", role_id="r-sales")                      # has the Role already
        await _account("boss", "ZZ Boss", role="admin")                             # an administrator
        rows = [row("ZZ Anil Mehra", "Manager", employee_id="MF2412007", joining_date="2024-12-08", blood_group="B+",
                    birth_date="1990-06-30", documents=["Resume"], user_id="a1", apply=True, set_role=True),
                row("ZZ Bina Rao", "Sales Executive", employee_id="MF2503009", user_id="a2", apply=True, set_role=True),
                row("ZZ Boss", "Manager", employee_id="MF2000001", user_id="boss", apply=True, set_role=True),
                row("ZZ Ishaan Moon", "Sales Executive", joining_date="2026-11-04", create_login=True)]
        res = await server.staff_import_apply(StaffImportApply(rows=rows), user=ADMIN)
        assert res.headers["cache-control"] == "no-store"
        out = json.loads(res.body)
        assert [u["name"] for u in out["updated"]] == ["ZZ Anil Mehra", "ZZ Bina Rao", "ZZ Boss"]
        assert out["roles_created"] == ["Manager"]                                  # "sales executive" already existed
        manager = await server.db.roles.find_one({"name": "Manager"})
        assert manager["tenant_id"] == "acme" and manager["permissions"] == ra.open_up(
            {"name": "Manager", "permissions": next(r for r in server.DEFAULT_ROLES if r["name"] == "Sales Manager")["permissions"]})[0]
        anil = await server.db.users.find_one({"id": "a1"})
        assert anil["role_id"] == manager["id"] and anil["employee"] == {
            "employee_id": "MF2412007", "designation": "Manager", "birth_date": "1990-06-30",
            "joining_date": "2024-12-08", "blood_group": "B+", "documents": ["Resume"]}
        assert (await server.db.roles.find_one({"id": "r-sales"}))["permissions"] == [{"module": "leads", "view": True, "scope": "own"}]
        boss = await server.db.users.find_one({"id": "boss"})
        assert boss.get("role_id", "") == "" and boss["employee"]["employee_id"] == "MF2000001"   # profile saved, Role left alone
        (made,) = out["created"]
        assert made["name"] == "ZZ Ishaan Moon" and made["username"] == "zz.moon" and made["role"] == "sales executive"
        new = await server.db.users.find_one({"username": "zz.moon"})
        assert new["tenant_id"] == "acme" and new["role"] == "user" and new["role_id"] == "r-sales" and new["active"] is True
        assert new["must_change_password"] is True and "password" not in new and made["temporary_password"] not in json.dumps(new, default=str)
        assert auth_mod.verify_password(made["temporary_password"], new["password_hash"])
        assert not auth_mod.password_problem(made["temporary_password"], "zz.moon", "ZZ Ishaan Moon")
        assert new["employee"]["joining_date"] == "2026-11-04"
        trail = await server.db.activities.find({"action": "staff_import"}).to_list(10)
        assert len(trail) == 4 and "temporary" not in json.dumps(trail, default=str).lower()
        audit = await server.db.audit_log.find_one({"action": "staff_import"})
        assert made["temporary_password"] not in audit["detail"]
    run(go())


def test_saving_twice_changes_nothing_the_second_time():
    async def go():
        await _account("a1", "ZZ Anil Mehra")
        rows = [row("ZZ Anil Mehra", "Manager", employee_id="MF2412007", user_id="a1", apply=True, set_role=True),
                row("ZZ Ishaan Moon", "Sales Executive", employee_id="MF2699001", create_login=True)]
        first = json.loads((await server.staff_import_apply(StaffImportApply(rows=rows), user=ADMIN)).body)
        assert len(first["created"]) == 1
        again = json.loads((await server.staff_import_apply(StaffImportApply(rows=rows), user=ADMIN)).body)
        assert again["created"] == [] and again["updated"] == [] and again["roles_created"] == []
        reasons = {s["name"]: s["reason"] for s in again["skipped"]}
        assert reasons["ZZ Anil Mehra"].startswith("nothing to change")
        assert "already has employee ID MF2699001" in reasons["ZZ Ishaan Moon"]       # not a second account
        assert await server.db.users.count_documents({}) == 2 and await server.db.roles.count_documents({}) == 2
    run(go())


def test_a_username_that_is_taken_gets_a_number_and_a_designation_with_no_role_makes_no_login():
    async def go():
        await _account("x", "Someone", tenant="globex", username="zz.moon")          # usernames are unique across companies
        rows = [row("ZZ Ishaan Moon", "Sales Executive", create_login=True), row("ZZ Pia Rao", "Plumber", create_login=True)]
        out = json.loads((await server.staff_import_apply(StaffImportApply(rows=rows), user=ADMIN)).body)
        assert [c["username"] for c in out["created"]] == ["zz.moon2"]
        assert out["skipped"] == [{"name": "ZZ Pia Rao", "reason": "no login made: there is no Role for “Plumber”"}]
    run(go())


def test_saving_stays_inside_the_company_and_refuses_what_is_not_staff():
    async def go():
        await _account("g1", "ZZ Globex Person", tenant="globex")
        await _account("old", "ZZ Gone", active=False)
        await _account("shared", "Reception", shared_login=True)
        await _account("held", "ZZ Holder", employee={"employee_id": "MF2412007"})
        await _account("a1", "ZZ Anil Mehra")
        rows = [row("ZZ Globex Person", "Manager", user_id="g1", apply=True, set_role=True),      # another company's account
                row("ZZ Gone", "Manager", user_id="old", apply=True),                              # no longer active
                row("Reception", "Receptionist", user_id="shared", set_role=True),                 # a shared login, not a person
                row("ZZ Anil Mehra", "Manager", employee_id="MF2412007", user_id="a1", apply=True),  # ID is someone else's
                row("ZZ Nothing", "Manager")]
        out = json.loads((await server.staff_import_apply(StaffImportApply(rows=rows), user=ADMIN)).body)
        assert out["updated"] == [] and out["created"] == []
        reasons = [s["reason"] for s in out["skipped"]]
        assert reasons[:3] == ["that account isn't one of your active staff"] * 3
        assert "already belongs to ZZ Holder" in reasons[3] and reasons[4] == "nothing was ticked for this person"
        assert "employee" not in await server.db.users.find_one({"id": "g1"})
        assert await server.db.roles.count_documents({"name": "Manager", "tenant_id": "globex"}) == 0
    run(go())


def test_one_account_can_only_be_used_once_in_a_list():
    async def go():
        await _account("a1", "ZZ Devi")
        rows = [row("ZZ Devi", "Receptionist", employee_id="MF2605013", user_id="a1", apply=True),
                row("ZZ Devi", "Receptionist", employee_id="MF2610017", user_id="a1", apply=True)]
        out = json.loads((await server.staff_import_apply(StaffImportApply(rows=rows), user=ADMIN)).body)
        assert len(out["updated"]) == 1 and out["skipped"][0]["reason"].startswith("that account was already used")
        assert (await server.db.users.find_one({"id": "a1"}))["employee"]["employee_id"] == "MF2605013"
    run(go())


def test_a_bad_row_stops_the_whole_save_before_anything_is_written():
    async def go():
        await _account("a1", "ZZ Anil Mehra")
        rows = [row("ZZ Anil Mehra", "Manager", user_id="a1", apply=True, set_role=True),
                row("ZZ Hari", "Manager", joining_date="whenever", create_login=True)]
        with pytest.raises(HTTPException) as e:
            await server.staff_import_apply(StaffImportApply(rows=rows), user=ADMIN)
        assert e.value.status_code == 400 and "joining date" in e.value.detail
        assert await server.db.roles.count_documents({}) == 0 and "employee" not in await server.db.users.find_one({"id": "a1"})
    run(go())


def test_only_an_administrator_can_use_it():
    import inspect
    for fn in (server.staff_import_preview, server.staff_import_apply):
        assert inspect.signature(fn).parameters["user"].default.dependency is server.require_admin
    with pytest.raises(HTTPException) as e:
        run(server.require_admin(REP))
    assert e.value.status_code == 403
