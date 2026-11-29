"""Navaki walk-ins (Analytics → Walk-ins): a walk-in counts as through Navaki when tagged referred_by Navaki, when
its Reference says Navaki, or when its phone is on a Navaki referral lead. The go-live load tags visitors who are on
the Navaki sheet; "Tag Navaki walk-ins" does the same for data already loaded, changing nothing else. Synthetic data."""
import asyncio
import io
import sys
from datetime import date
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import analytics as an  # noqa: E402
import auth  # noqa: E402
import go_live_import as gl  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}

BOOK = {
    "Visitors": [
        ("Sl. No", "Date", "Cust Name & Location", "Reference", "Phone Number", "Requirement", "Attend person",
         "Site Visit", "Remarks", "STATUS & BALANCE", "Ticket Value"),
        (1, "02/04/26", "Asha - Kondapur", "Walk In", 9876500011.0, "Sofa", "GK", None, "", None, None),
        (2, "03/04/26", "Bala - Gachibowli", "Navaki", 9876500012.0, "Bed", "GK", None, "", None, None),
        (3, "04/04/26", "Charu - Madhapur", "Google", 9876500013.0, "Dining", "GK", None, "", None, None),
    ],
    "Navaki": [
        ("S.NO", "DATE", "CLIENT NAMES/LOCATION", "MOBILE NUMBER", "REFERS"),
        (1, "01/04/26", "Asha - Kondapur", 9876500011.0, "Sita"),     # walked in later: tag the walk-in
        (2, "01/04/26", "Dinesh - Kokapet", 9876500014.0, "Sita"),    # never came: a lead
    ],
}


def _book() -> bytes:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for title, rows in BOOK.items():
        ws = wb.create_sheet(title)
        for r in rows:
            ws.append(list(r))
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def test_loader_tags_walk_ins_on_the_navaki_sheet():
    res = gl.build(gl.load_workbooks([("AF Sheet.xlsx", _book())]))
    vis = {v["name"]: v for v in res["records"]["visitors"]}
    assert vis["Asha"]["referred_by"] == "Navaki" and not vis["Charu"].get("referred_by")
    assert [l["name"] for l in res["records"]["leads"]] == ["Dinesh"]
    assert gl.navaki_phones(gl.load_workbooks([("AF Sheet.xlsx", _book())])) == {"9876500011", "9876500014"}


def test_walkins_summary_counts_navaki_three_ways():
    visitors = [
        {"date": "2026-04-02", "name": "Asha", "phone": "9876500011", "referred_by": "Navaki", "customer_id": "c1"},
        {"date": "2026-04-03", "name": "Bala", "phone": "9876500012", "reference": "Navaki"},
        {"date": "2026-04-05", "name": "Esha", "phone": "+91 98765 00015", "reference": "Walk In"},  # on a Navaki lead
        {"date": "2026-04-06", "name": "Farid", "phone": "9876500016", "reference": "Ar. Ramesh"},
        {"date": "2026-04-07", "name": "Gita", "phone": "9876500017", "reference": ""},
        {"date": "2026-03-02", "name": "Old", "phone": "9876500018", "reference": "navaki"},           # last period
    ]
    quotes = [{"date": "2026-04-04", "customer_id": "c1"}, {"date": "2026-04-08", "phone": "9876500016"}]
    sales = [{"date": "2026-04-10", "customer_id": "c1", "value": 150000},
             {"date": "2026-04-11", "phone": "9876500012", "value": 80000, "stage": "Cancelled"}]
    out = an.walkins_summary(visitors, quotes, sales, {"9876500015"}, date(2026, 4, 1), date(2026, 4, 30))
    k = {x["key"]: x for x in out["kpis"]}
    assert (k["footfall"]["value"], k["navaki"]["value"], k["navaki"]["prev"]) == (5, 3, 1)
    nav = {r["key"]: r for r in out["tables"]["by_type"]}["navaki"]
    assert (nav["share"], nav["quoted"], nav["ordered"], nav["value"]) == (60.0, 1, 1, 150000)
    assert k["architect_referral"]["value"] == 1 and k["regular"]["value"] == 1     # "Ar. Ramesh"; Gita
    src = {r["name"]: r for r in out["tables"]["by_source"]}
    assert src["Navaki"]["walkins"] == 3 and src["Architect"]["quoted"] == 1 and src["Direct walk-in"]["walkins"] == 1
    assert [r["name"] for r in out["tables"]["navaki"]] == ["Esha", "Bala", "Asha"]
    assert sum(r["navaki"] for r in out["series"]["trend"]) == 3


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["navaki"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_one({"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"})
        await db.visitors.insert_many([
            {"id": "v1", "tenant_id": T, "date": "2026-04-02", "name": "Asha", "phone": "9876500011"},
            {"id": "v2", "tenant_id": T, "date": "2026-04-03", "name": "Hari", "phone": "9876500019",
             "referred_by": "Architect expo"},
            {"id": "vx", "tenant_id": "othercorp", "date": "2026-04-03", "name": "X", "phone": "9876500011"}])
        await db.leads.insert_one({"id": "l1", "tenant_id": T, "name": "Dinesh", "phone": "9876500014",
                                   "source": "Referral", "reference": "Navaki (Sita)", "date": "2026-04-01"})
    asyncio.run(seed())
    return TestClient(server.app), db


def test_tag_navaki_route_changes_only_matching_walk_ins(api):
    client, db = api
    r = client.post("/api/admin/go-live/tag-navaki", headers=ADMIN,
                    files=[("files", ("AF Sheet.xlsx", _book(), "application/octet-stream"))])
    assert r.status_code == 200, r.text
    assert r.json()["tagged"] == 1
    one = lambda i: asyncio.run(db.visitors.find_one({"id": i}))
    assert one("v1")["referred_by"] == "Navaki" and one("vx").get("referred_by") is None   # not another company's
    assert one("v2")["referred_by"] == "Architect expo"
    # The Walk-ins tab now counts her.
    hub = client.get("/api/analytics/hub/walkins?start=2026-04-01&end=2026-04-30", headers=ADMIN).json()
    assert {x["key"]: x["value"] for x in hub["kpis"]}["navaki"] == 1
