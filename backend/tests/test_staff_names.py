"""Staff names on records (docs/STAFF_NAMES.md): old spellings fold into one staff account, joint entries share the
credit, the scorecard shows one row per person. Synthetic names only."""
import asyncio
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import dashboard_scorecard as ds  # noqa: E402
import staff_names as sn  # noqa: E402

TODAY = date.today()
D = lambda n: (TODAY + timedelta(days=n)).isoformat()   # noqa: E731

USERS = [{"id": "u-ann", "name": "Ann Rao", "username": "ann"},
         {"id": "u-bo", "name": "Bo", "username": "bo"},
         {"id": "u-cy", "name": "Cy Das", "username": "cy"},
         {"id": "u-old", "name": "Old Hand", "active": False},
         {"id": "u-desk", "name": "Front Desk", "shared_login": True}]
ALIASES = {"A.R": ["u-ann"], "AR": ["u-ann"], "Bo sir": ["u-bo"], "#NAME?": [], "x": []}


def staff():
    return sn.Staff(USERS, ALIASES)


# ---- reading a typed name ----

def test_parts_split_joint_entries_but_not_hyphens():
    assert sn.parts("Ann/Bo") == ["Ann", "Bo"]
    assert sn.parts(" Ann and Bo ") == ["Ann", "Bo"]
    assert sn.parts("Ann\\Bo") == ["Ann", "Bo"]
    assert sn.parts("Bo & Ann") == ["Bo", "Ann"]
    assert sn.parts("AR - Ann Rao") == ["AR - Ann Rao"]
    assert sn.parts("") == []


@pytest.mark.parametrize("typed,ids", [
    ("Ann Rao", ["u-ann"]), ("ann rao ", ["u-ann"]), ("A.R", ["u-ann"]), ("ar", ["u-ann"]), ("Bo sir", ["u-bo"]),
    ("AR/Bo", ["u-ann", "u-bo"]), ("Bo and A.R", ["u-bo", "u-ann"]), ("AR/Ann Rao", ["u-ann"]),
    ("ann", ["u-ann"]),                                                     # a username, when no one is called that
])
def test_resolve_known_names(typed, ids):
    r = staff().resolve(typed)
    assert r["status"] == "ok" and [p["id"] for p in r["people"]] == ids


def test_resolve_junk_and_unknown():
    s = staff()
    assert s.resolve("#NAME?")["status"] == "nobody" and s.resolve("")["status"] == "nobody"
    r = s.resolve("AR/Zed")
    assert r["status"] == "unknown" and r["unknown"] == ["Zed"]
    assert s.resolve("Old Hand")["status"] == "unknown"                     # an account that is switched off


def test_even_split_adds_to_100():
    assert sn.even_split(2) == [50, 50] and sn.even_split(3) == [34, 33, 33] and sum(sn.even_split(7)) == 100


# ---- shared credit from the form ----

def test_clean_team_rules():
    s, owner = staff(), {"id": "u-ann", "name": "Ann Rao"}
    team = sn.clean_team([{"id": "u-bo", "pct": 40}, {"id": "u-ann", "pct": 60}], owner, s)
    assert team == [{"id": "u-ann", "name": "Ann Rao", "pct": 60}, {"id": "u-bo", "name": "Bo", "pct": 40}]
    assert sn.clean_team([], owner, s) == [] and sn.clean_team([{"id": "u-ann", "pct": 100}], owner, s) == []
    for bad in ([{"id": "u-ann", "pct": 60}, {"id": "u-bo", "pct": 30}],                 # not 100
                [{"id": "u-ann", "pct": 50}, {"id": "u-old", "pct": 50}],                # switched off
                [{"id": "u-ann", "pct": 50}, {"id": "u-desk", "pct": 50}],               # a shared login
                [{"id": "u-bo", "pct": 50}, {"id": "u-cy", "pct": 50}],                  # owner left out
                [{"id": "u-ann", "pct": 50}, {"id": "u-ann", "pct": 50}],                # twice
                [{"id": "u-ann", "pct": 25}, {"id": "u-bo", "pct": 25}, {"id": "u-cy", "pct": 25},
                 {"id": "u-x", "pct": 25}],
                "Ann and Bo"):
        with pytest.raises(sn.TeamError):
            sn.clean_team(bad, owner, s)


# ---- saving a record ----

def test_shape_owner_folds_old_spellings_and_joint_entries():
    s = staff()
    doc = {"attend_person": "A.R", "team_credit": []}
    sn.shape_owner("visitors", doc, None, s)
    assert doc["attend_person"] == "Ann Rao" and doc["attend_person_id"] == "u-ann" and "team_credit" not in doc
    doc = {"by_user": "AR/Bo", "team_credit": []}
    sn.shape_owner("quotes", doc, None, s)
    assert doc["by_user"] == "Ann Rao" and doc["by_user_id"] == "u-ann"
    assert doc["team_credit"] == [{"id": "u-ann", "name": "Ann Rao", "pct": 50}, {"id": "u-bo", "name": "Bo", "pct": 50}]
    doc = {"assigned_to": "#NAME?"}
    sn.shape_owner("leads", doc, None, s)
    assert doc["assigned_to"] == "" and doc["assigned_to_id"] == ""


def test_shape_owner_leaves_plain_and_unknown_names_unless_strict():
    s = staff()
    doc = {"by_user": "bo"}                       # an exact staff name or username is left for record_owners
    sn.shape_owner("sales", doc, None, s)
    assert doc == {"by_user": "bo"}
    doc = {"by_user": "Someone New"}
    sn.shape_owner("sales", doc, None, s)
    assert doc == {"by_user": "Someone New"}
    with pytest.raises(sn.OwnerError):
        sn.shape_owner("sales", {"by_user": "Someone New"}, None, s, strict=True)
    # Strict still lets an unchanged old name be saved again with an unrelated edit.
    sn.shape_owner("sales", {"by_user": "Someone New"}, {"by_user": "someone new"}, s, strict=True)
    sn.shape_owner("sales", {"by_user": ""}, None, s, strict=True)


def test_shape_owner_team_from_the_form_and_owner_changes():
    s = staff()
    team = [{"id": "u-ann", "pct": 70}, {"id": "u-cy", "pct": 30}]
    doc = {"assigned_to": "Ann Rao", "assigned_to_id": "u-ann", "team_credit": team}
    sn.shape_owner("leads", doc, None, s)
    assert [(t["id"], t["pct"]) for t in doc["team_credit"]] == [("u-ann", 70), ("u-cy", 30)]
    with pytest.raises(sn.TeamError):
        sn.shape_owner("leads", {"assigned_to": "Bo", "team_credit": team}, None, s)
    with pytest.raises(sn.OwnerError):                                    # a team needs a known owner
        sn.shape_owner("leads", {"assigned_to": "Someone New", "team_credit": team}, None, s)
    stored = {"assigned_to": "Ann Rao", "assigned_to_id": "u-ann", "team_credit": doc["team_credit"]}
    # The form resends the same team with an unrelated edit: nothing to check, nothing changes.
    same = {"assigned_to": "Ann Rao", "assigned_to_id": "u-ann", "team_credit": list(stored["team_credit"])}
    sn.shape_owner("leads", same, stored, s)
    assert "team_credit" not in same
    # A new owner outside the stored team drops the team; one inside keeps it.
    moved = {"assigned_to": "Bo", "assigned_to_id": "u-bo", "team_credit": list(stored["team_credit"])}
    sn.shape_owner("leads", moved, stored, s)
    assert moved["team_credit"] == []
    kept = {"assigned_to": "Cy Das", "assigned_to_id": "u-cy"}
    sn.shape_owner("leads", kept, stored, s)
    assert "team_credit" not in kept
    # A team change on its own is checked against the stored owner.
    with pytest.raises(sn.TeamError):
        sn.shape_owner("leads", {"team_credit": [{"id": "u-bo", "pct": 50}, {"id": "u-cy", "pct": 50}]}, stored, s)


# ---- the scorecard ----

def _rows():
    visitors = [{"id": "v1", "date": D(0), "attend_person": "Ann Rao", "attend_person_id": "u-ann"},
                {"id": "v2", "date": D(0), "attend_person": "A.R"},
                {"id": "v3", "date": D(0), "attend_person": "AR/Bo"},
                {"id": "v4", "date": D(0), "attend_person": "#NAME?"},
                {"id": "v5", "date": D(0), "attend_person": "Zed"}]
    quotes = [{"id": "q1", "date": D(0), "by_user": "Ann Rao", "by_user_id": "u-ann", "stage": "Sent", "value": 1000,
               "team_credit": [{"id": "u-ann", "name": "Ann Rao", "pct": 60}, {"id": "u-bo", "name": "Bo", "pct": 40}]},
              {"id": "q2", "date": D(0), "by_user": "Bo sir", "stage": "Sent", "value": 500}]
    return {"visitors": visitors, "quotes": quotes}


def test_scorecard_one_row_per_person_with_shared_credit():
    out = ds.build(rows=_rows(), today=TODAY, period="month", staff=staff())
    people = {p["name"]: p for p in out["people"]}
    assert people["Ann Rao"]["walkins"] == 3 and people["Bo"]["walkins"] == 1       # A.R and the joint fold in
    assert people["Unassigned"]["walkins"] == 1 and people["Zed"]["walkins"] == 1
    assert people["Ann Rao"]["quotes"] == 1 and people["Ann Rao"]["quote_value"] == 600   # 60% of 1000
    assert people["Bo"]["quotes"] == 2 and people["Bo"]["quote_value"] == 900             # 40% of 1000 + 500
    assert people["Ann Rao"]["shared"] == 2 and people["Bo"]["shared"] == 2
    assert out["people"][-1]["name"] == "Unassigned"
    # Without the staff list the rows still group by the name as typed (spacing and capitals aside).
    raw = {p["name"] for p in ds.build(rows=_rows(), today=TODAY, period="month")["people"]}
    assert {"A.R", "AR/Bo", "#NAME?"} <= raw


def test_scorecard_drill_down_follows_the_person():
    rec = ds.metric_records(metric="walkins", rows=_rows(), today=TODAY, period="month", person="Ann Rao",
                            staff=staff())
    assert {r["id"] for r in rec["rows"]} == {"v1", "v2", "v3"}
    owners = {r["id"]: r["owner"] for r in rec["rows"]}
    assert owners["v3"] == "Ann Rao & Bo"


def test_drill_down_money_is_the_persons_share():
    # The scorecard gives Bo 40% of q1's 1000 plus q2's 500; the records behind his cell add up to the same 900.
    rec = ds.metric_records(metric="quotes", rows=_rows(), today=TODAY, period="month", person="Bo", staff=staff())
    assert {r["id"]: r["value"] for r in rec["rows"]} == {"q1": 400, "q2": 500}
    assert rec["total"] == 900
    # With no person picked the full value shows.
    rec = ds.metric_records(metric="quotes", rows=_rows(), today=TODAY, period="month", staff=staff())
    assert {r["id"]: r["value"] for r in rec["rows"]} == {"q1": 1000, "q2": 500}


def test_someone_who_left_keeps_their_share_on_an_edit():
    s = staff()
    owner = {"id": "u-ann", "name": "Ann Rao"}
    team = [{"id": "u-ann", "pct": 50}, {"id": "u-old", "pct": 50}]
    with pytest.raises(sn.TeamError):
        sn.clean_team(team, owner, s)                                   # can't add a switched-off account
    assert [t["id"] for t in sn.clean_team(team, owner, s, keep=["u-old"])] == ["u-ann", "u-old"]


def test_converting_a_walk_in_keeps_its_shared_credit():
    import visitor_lead
    team = [{"id": "u-ann", "name": "Ann Rao", "pct": 50}, {"id": "u-bo", "name": "Bo", "pct": 50}]
    lead = visitor_lead.lead_fields({"name": "Asha", "attend_person": "Ann Rao", "attend_person_id": "u-ann",
                                     "team_credit": team}, D(0))
    assert lead["assigned_to_id"] == "u-ann" and lead["team_credit"] == team
    assert visitor_lead.lead_fields({"name": "Asha"}, D(0))["team_credit"] == []
    fills = visitor_lead.blank_fills({"name": "Asha"}, {"attend_person": "Ann Rao", "attend_person_id": "u-ann",
                                                        "team_credit": team}, D(0))
    assert fills["team_credit"] == team


# ---- the one-off migration's plan ----

def test_plan_record():
    s = staff()
    assert sn.plan_record({"attend_person": "A.R"}, "visitors", s) == {
        "$set": {"attend_person": "Ann Rao", "attend_person_id": "u-ann", "owner_was": "A.R"}}
    plan = sn.plan_record({"by_user": "AR/Bo"}, "quotes", s)["$set"]
    assert plan["by_user_id"] == "u-ann" and len(plan["team_credit"]) == 2 and plan["owner_was"] == "AR/Bo"
    assert sn.plan_record({"assigned_to": "#NAME?"}, "leads", s) == {
        "$set": {"assigned_to": "", "assigned_to_id": "", "owner_was": "#NAME?"}}
    assert sn.plan_record({"by_user": "Zed"}, "sales", s) is None                     # unknown: reported, untouched
    assert sn.plan_record({"by_user": "Ann Rao", "by_user_id": "u-ann"}, "sales", s) is None
    assert sn.plan_record({"by_user": "ann rao", "by_user_id": "u-ann"}, "sales", s) == {"$set": {"by_user": "Ann Rao"}}


# ---- through the API ----

def test_saving_through_the_api_uses_the_staff_list(monkeypatch):
    from fastapi.testclient import TestClient
    from mongomock_motor import AsyncMongoMockClient

    import auth
    import server

    t = server.DEFAULT_TENANT
    db = AsyncMongoMockClient()["staff_names"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([{"id": "u-ann", "tenant_id": t, "username": "ann", "name": "Ann Rao",
                                     "role": "admin"},
                                    {"id": "u-bo", "tenant_id": t, "username": "bo", "name": "Bo", "role": "admin"}])
        await db.settings.insert_one({"key": "staff_names", "tenant_id": t, "aliases": {"A.R": ["u-ann"]}})
    asyncio.run(seed())
    admin = {"Authorization": "Bearer " + auth.create_token("u-ann", "ann", "admin")}
    with TestClient(server.app) as api:
        r = api.post("/api/quotes", headers=admin, json={"date": D(0), "customer": "ZZ Staff", "by_user": "A.R/Bo",
                                                        "value": 100})
        assert r.status_code == 200, r.text
        q = r.json()
        assert q["by_user"] == "Ann Rao" and q["by_user_id"] == "u-ann"
        assert [(m["id"], m["pct"]) for m in q["team_credit"]] == [("u-ann", 50), ("u-bo", 50)]
        bad = api.put(f"/api/quotes/{q['id']}", headers=admin,
                      json={**q, "team_credit": [{"id": "u-ann", "pct": 90}, {"id": "u-bo", "pct": 20}]})
        assert bad.status_code == 400 and "100%" in bad.json()["detail"]
        ok = api.put(f"/api/quotes/{q['id']}", headers=admin,
                     json={**q, "team_credit": [{"id": "u-ann", "pct": 70}, {"id": "u-bo", "pct": 30}]})
        assert ok.status_code == 200, ok.text
        assert [m["pct"] for m in ok.json()["team_credit"]] == [70, 30]
        # Strict names: a new name that is no staff account is refused.
        asyncio.run(db.settings.update_one({"key": "staff_names"}, {"$set": {"strict": True}}))
        r = api.post("/api/quotes", headers=admin, json={"date": D(0), "customer": "ZZ Two", "by_user": "Someone",
                                                        "value": 1})
        assert r.status_code == 400 and "team list" in r.json()["detail"]


def test_migration_dry_run_apply_and_undo(capsys):
    from mongomock_motor import AsyncMongoMockClient

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    import staff_names_migrate as mig

    db = AsyncMongoMockClient()["staff_migrate"]
    t = "acme"

    async def go():
        await db.users.insert_many([{"id": "u-ann", "tenant_id": t, "name": "Ann Rao"},
                                    {"id": "u-bo", "tenant_id": t, "name": "Bo"}])
        await db.visitors.insert_many([{"id": "v1", "tenant_id": t, "attend_person": "A.R"},
                                       {"id": "v2", "tenant_id": t, "attend_person": "A.R/Bo"},
                                       {"id": "v3", "tenant_id": t, "attend_person": "#NAME?"},
                                       {"id": "v4", "tenant_id": t, "attend_person": "Zed"},
                                       {"id": "v5", "tenant_id": "other", "attend_person": "A.R"}])
        await db.commission_payouts.insert_one({"id": "p1", "tenant_id": t, "payee_type": "user", "payee": "a.r"})
        mapping = {"aliases": {"A.R": ["Ann Rao"], "#NAME?": []}}
        await mig.run(db, t, mapping, apply=False, strict=False)
        assert (await db.visitors.find_one({"id": "v1"}))["attend_person"] == "A.R"      # dry run writes nothing
        with pytest.raises(ValueError):
            await mig.run(db, t, {"aliases": {"X": ["Nobody Here"]}}, apply=False, strict=False)
        await mig.run(db, t, mapping, apply=True, strict=True)
        v = {r["id"]: r for r in await db.visitors.find({}, {"_id": 0}).to_list(10)}
        assert (v["v1"]["attend_person"], v["v1"]["attend_person_id"], v["v1"]["owner_was"]) == ("Ann Rao", "u-ann", "A.R")
        assert [m["id"] for m in v["v2"]["team_credit"]] == ["u-ann", "u-bo"]
        assert v["v3"]["attend_person"] == "" and v["v4"]["attend_person"] == "Zed"
        assert v["v5"]["attend_person"] == "A.R"                                          # another company untouched
        assert (await db.commission_payouts.find_one({"id": "p1"}))["payee"] == "Ann Rao"
        setting = await db.settings.find_one({"key": "staff_names", "tenant_id": t})
        assert setting["aliases"] == {"A.R": ["u-ann"], "#NAME?": []} and setting["strict"] is True
        run_id = setting["last_run"]
        await mig.undo(db, run_id)
        assert await db.settings.find_one({"key": "staff_names", "tenant_id": t}) is None     # name settings put back
        v1 = await db.visitors.find_one({"id": "v1"})
        assert v1["attend_person"] == "A.R" and "owner_was" not in v1 and "attend_person_id" not in v1
        assert "team_credit" not in await db.visitors.find_one({"id": "v2"})
        assert (await db.commission_payouts.find_one({"id": "p1"}))["payee"] == "a.r"
    asyncio.run(go())
    assert "Zed" in capsys.readouterr().out


def test_migration_keeps_former_staff_as_no_login_accounts():
    from mongomock_motor import AsyncMongoMockClient

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    import staff_names_migrate as mig

    db = AsyncMongoMockClient()["staff_migrate_former"]
    t = "acme"

    async def go():
        await db.users.insert_many([{"id": "u-ann", "tenant_id": t, "name": "Ann Rao", "username": "ann"},
                                    {"id": "u-gone", "tenant_id": t, "name": "Gone Already", "active": False}])
        await db.visitors.insert_many([{"id": "v1", "tenant_id": t, "attend_person": "Old Timer"},
                                       {"id": "v2", "tenant_id": t, "attend_person": "ann/OT"},
                                       {"id": "v3", "tenant_id": t, "attend_person": "Gone Already"}])
        mapping = {"aliases": {"OT": ["Old Timer"]}, "no_login": ["Old Timer", "Gone Already"]}
        await mig.run(db, t, mapping, apply=False, strict=False)
        assert await db.users.count_documents({"tenant_id": t}) == 2                        # dry run makes nobody
        await mig.run(db, t, mapping, apply=True, strict=False)
        made = await db.users.find_one({"name": "Old Timer"})
        assert made["active"] is False and made["no_login"] is True and "pin_hash" not in made
        assert await db.users.count_documents({"name": "Gone Already"}) == 1               # existing account reused
        v = {r["id"]: r for r in await db.visitors.find({}, {"_id": 0}).to_list(10)}
        assert v["v1"]["attend_person_id"] == made["id"]
        assert [m["id"] for m in v["v2"]["team_credit"]] == ["u-ann", made["id"]]
        assert v["v3"]["attend_person_id"] == "u-gone"
        run_id = (await db.settings.find_one({"key": "staff_names", "tenant_id": t}))["last_run"]
        await mig.undo(db, run_id)
        assert await db.users.find_one({"name": "Old Timer"}) is None
        assert await db.users.count_documents({"name": "Gone Already"}) == 1
        assert (await db.visitors.find_one({"id": "v1"}))["attend_person"] == "Old Timer"
    asyncio.run(go())


def test_madio_mapping_file_reads_every_scorecard_spelling():
    import json

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    import staff_names_migrate as mig

    mapping = json.loads((Path(__file__).resolve().parents[1] / "tools" / "staff_names_mapping.json").read_text())
    users = [{"id": f"u-{n}", "name": n, "tenant_id": "madio"}
             for n in ("GK - Ganesh Kumar", "MF - Rooth", "Prashasak - Jagadeesh", "Mitwa", "Reception", "IT Team")]
    # Partners sign in with their own logins (matched by username); Kiran's is the shared Promoter login.
    users += [{"id": "u-kiran-b", "name": "Kiran B", "username": "pr_kiran", "tenant_id": "madio"},
              {"id": "u-raghu", "name": "Raghunandan", "username": "pr_raghu", "tenant_id": "madio"},
              {"id": "u-naveen", "name": "Naveen", "username": "pr_naveen", "tenant_id": "madio"},
              {"id": "u-kiran", "name": "Promoter - Kiran", "username": "promoter", "shared_login": True,
               "role": "admin", "tenant_id": "madio"}]
    made = mig.no_login_accounts(mapping, users, "madio", "run")
    users += made
    full = {**mapping, "aliases": {**{n: [n] for n in mapping["no_login"]}, **mapping["aliases"]}}
    s = sn.Staff(users, mig.aliases_to_ids(full, users))

    def who(typed):
        r = s.resolve(typed)
        return r["status"], [p["name"] for p in r["people"]]

    for typed in ("GK", "G.K", "GK - Ganesh Kumar", "Ganesh Kumar Kantam Reddy"):
        assert who(typed) == ("ok", ["GK - Ganesh Kumar"])
    for typed in ("Jagadish", "Jagadish MF", "Jagdish", "Jagadeesh sir", "Prashasak - Jagadeesh", "Jags"):
        assert who(typed) == ("ok", ["Prashasak - Jagadeesh"])
    for typed in ("Raghu", "Raghu MF", "Raghu Sir"):
        assert who(typed) == ("ok", ["Raghunandan"])
    for typed in ("Ram", "Ramakrishna", "Rama Kirshan"):
        assert who(typed) == ("ok", ["Ramakrishna"])
    assert who("Rooth/Gk") == ("ok", ["MF - Rooth", "GK - Ganesh Kumar"])
    assert who("GK/Jagadish") == ("ok", ["GK - Ganesh Kumar", "Prashasak - Jagadeesh"])
    assert who("Rooth/Nenmu") == ("ok", ["MF - Rooth", "Nenmu"])
    assert who("Jagdeesh&Rooth") == ("ok", ["Prashasak - Jagadeesh", "MF - Rooth"])
    assert who("Rooth\\Gk") == ("ok", ["MF - Rooth", "GK - Ganesh Kumar"])
    for typed in ("Kiran Sir", "Kiran Smiley", "Promoter"):
        assert who(typed) == ("ok", ["Promoter - Kiran"])
    assert who("Naveen Smiley") == ("ok", ["Naveen"])
    assert not {"Naveen Smiley", "Kiran Smiley"} & set(mapping["no_login"])     # partners get no switched-off record
    for typed in ("Reception", "IT Team", "Mitwa"):                 # logins of their own: records stay with them
        assert who(typed) == ("ok", [typed])
    assert who("Rooth") == ("ok", ["MF - Rooth"]) and who("Rooth-Online") == ("ok", ["MF - Rooth"])
    for typed in ("#NAME?", "?", "c", "Gowtham Hive"):
        assert who(typed)[0] == "nobody"
    assert who("Mitwa") == ("ok", ["Mitwa"])
    for typed in ("KK", "Asad", "Venkat", "Mahesh"):            # left: kept under a no-login account
        assert who(typed) == ("ok", [typed])
    assert who("Zed")[0] == "unknown"                           # anything else stays as typed and is listed
    assert {a["name"] for a in made} == set(mapping["no_login"])


def test_cleanup_screen_trial_run_apply_and_undo(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from mongomock_motor import AsyncMongoMockClient

    import auth
    import server

    t = server.DEFAULT_TENANT
    db = AsyncMongoMockClient()["staff_cleanup"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    mapping = tmp_path / "mapping.json"
    mapping.write_text(json.dumps({"aliases": {"A.R": ["Ann Rao"], "#NAME?": []}, "no_login": ["Old Hand"]}))
    monkeypatch.setattr(server, "_STAFF_MAPPING_FILE", mapping)

    async def seed():
        await db.users.insert_many([{"id": "u-ann", "tenant_id": t, "username": "ann", "name": "Ann Rao",
                                     "role": "admin"},
                                    {"id": "u-bo", "tenant_id": t, "username": "bo", "name": "Bo", "role": "user"}])
        await db.visitors.insert_many([{"id": "v1", "tenant_id": t, "attend_person": "A.R"},
                                       {"id": "v2", "tenant_id": t, "attend_person": "Old Hand/Bo"},
                                       {"id": "v3", "tenant_id": t, "attend_person": "#NAME?"}])
    asyncio.run(seed())
    admin = {"Authorization": "Bearer " + auth.create_token("u-ann", "ann", "admin")}
    staff = {"Authorization": "Bearer " + auth.create_token("u-bo", "bo", "user")}
    with TestClient(server.app) as api:
        assert api.get("/api/admin/staff-names/cleanup", headers=staff).status_code == 403
        trial = api.get("/api/admin/staff-names/cleanup", headers=admin)
        assert trial.status_code == 200, trial.text
        body = trial.json()
        assert body["applied"] is False and body["collections"]["visitors"]["count"] == 3
        assert body["accounts"] == ["Old Hand"] and body["runs"] == []
        assert asyncio.run(db.visitors.find_one({"id": "v1"}))["attend_person"] == "A.R"       # trial writes nothing
        assert asyncio.run(db.users.count_documents({"name": "Old Hand"})) == 0
        done = api.post("/api/admin/staff-names/cleanup", headers=admin)
        assert done.status_code == 200, done.text
        run_id = done.json()["run_id"]
        assert asyncio.run(db.visitors.find_one({"id": "v1"}))["attend_person"] == "Ann Rao"
        old = asyncio.run(db.users.find_one({"name": "Old Hand"}))
        assert old["active"] is False and old["no_login"] is True
        assert [r["run_id"] for r in api.get("/api/admin/staff-names/cleanup", headers=admin).json()["runs"]] == [run_id]
        back = api.post("/api/admin/staff-names/cleanup/undo", headers=admin, json={"run_id": run_id})
        assert back.status_code == 200, back.text
        assert back.json()["accounts"] == 1
        assert asyncio.run(db.visitors.find_one({"id": "v1"}))["attend_person"] == "A.R"
        assert asyncio.run(db.users.count_documents({"name": "Old Hand"})) == 0
        assert asyncio.run(db.settings.find_one({"key": "staff_names", "tenant_id": t})) is None
