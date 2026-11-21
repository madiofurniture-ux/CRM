"""Procurement: vendor quotation requests (docs/VENDOR_RFQ.md). Ask several vendors, record their quotes, compare,
turn only the chosen one into a vendor order; the others end Lost / Expired / Declined / No response. Synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402
import vendor_rfq as rfq  # noqa: E402

STRICT_ROLES = True
TENANT = server.DEFAULT_TENANT
OTHER = "other-co"
NOW = "2026-10-01T00:00:00+00:00"
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


def _user(uid, username, role="user", tenant=TENANT, **extra):
    return {"id": uid, "tenant_id": tenant, "username": username, "name": username.title(), "role": role,
            "pin_hash": "x", "icon": "XX", "color": "#333333", "pages": [], "created_at": NOW, **extra}


WHO = {"boss": ("adm", "admin"), "buyer": ("buy", "user"), "viewer": ("vie", "user"), "sales": ("sal", "user"),
       "outsider": ("out", "admin")}


async def _seed(db):
    await db.users.insert_many([
        _user("adm", "boss", "admin", pages=None),
        _user("buy", "buyer", role_id="r-buy"),
        _user("vie", "viewer", role_id="r-view"),
        _user("sal", "sales", role_id="r-sales"),
        _user("out", "outsider", "admin", tenant=OTHER, pages=None),
    ])
    await db.roles.insert_many([
        {"id": "r-buy", "tenant_id": TENANT, "name": "Buyer",
         "permissions": [grant("vendor-orders", "view", "create", "edit")]},
        {"id": "r-view", "tenant_id": TENANT, "name": "View", "permissions": [grant("vendor-orders", "view")]},
        {"id": "r-sales", "tenant_id": TENANT, "name": "Sales", "permissions": [grant("quotes", "view")]},
    ])
    await db.vendors.insert_many([
        {"id": f"v{i}", "tenant_id": TENANT, "name": f"ZZ Vendor {i}", "code": f"VEN-00{i}", "phone": f"900000000{i}",
         "vendor_type": "Manufacturer", "created_at": NOW} for i in (1, 2, 3, 4)
    ] + [{"id": "vx", "tenant_id": OTHER, "name": "Other", "code": "VEN-900", "created_at": NOW}])
    await db.quotes.insert_one({"id": "q1", "tenant_id": TENANT, "quote_no": "QT-0001", "customer": "ZZ Test Customer",
                                "phone": "9000000099", "division": "D&W", "lead_id": "l1", "customer_id": "c1",
                                "project_id": "", "version": 1, "date": "2026-10-01", "by_user": "Boss",
                                "stage": "Sent", "grand_total": 250000})
    await db.quote_lines.insert_many([
        {"id": "ql1", "tenant_id": TENANT, "quote_id": "q1", "version": 1, "description": "Sliding window",
         "typology": "T-05", "qty": 4, "rate": 30000, "cost_rate": 900, "w": 1800, "h": 1500, "dim_unit": "mm",
         "specs": {"Glass": "6 mm clear", "Series": "3 track"}, "created_at": NOW},
        {"id": "ql2", "tenant_id": TENANT, "quote_id": "q1", "version": 1, "description": "Main door", "qty": 1,
         "rate": 80000, "created_at": "2026-10-01T00:00:01+00:00"},
    ])
    await db.leads.insert_one({"id": "l1", "tenant_id": TENANT, "name": "ZZ Test Customer", "division": "D&W",
                               "customer_id": "c1", "date": "2026-09-01"})
    await db.customers.insert_one({"id": "c1", "tenant_id": TENANT, "name": "ZZ Test Customer", "phone": "9000000099"})


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["rfq"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(_seed(db))
    return TestClient(server.app), db


def _do(client, who, method, path, body=None):
    uid, role = WHO[who]
    headers = {"Authorization": "Bearer " + auth.create_token(uid, who, role)}
    return client.request(method, f"/api{path}", headers=headers, **({"json": body} if body is not None else {}))


def _new(client, who="buyer", **kw):
    body = {"title": "Windows for ZZ site", "quote_id": "q1", "copy_quote_lines": True,
            "vendor_ids": ["v1", "v2", "v3"], "respond_by": "2026-12-01", **kw}
    r = _do(client, who, "POST", "/vendor-rfqs", body)
    assert r.status_code == 200, r.text
    return r.json()


def _quote(client, rid, resp_id, who="buyer", **body):
    r = _do(client, who, "PUT", f"/vendor-rfqs/{rid}/vendors/{resp_id}/quote", body)
    assert r.status_code == 200, r.text
    return r.json()


def test_a_request_takes_the_quotations_lines_and_links_but_never_its_prices(world):
    client, _ = world
    out = _new(client)
    assert out["rfq_no"].startswith("RFQ-") and out["status"] == "Draft"
    assert (out["lead_id"], out["customer_id"], out["division"], out["client_name"]) == \
        ("l1", "c1", "D&W", "ZZ Test Customer")
    assert [ln["description"] for ln in out["lines"]] == ["T-05 Sliding window", "Main door"]
    first = out["lines"][0]
    assert first["qty"] == 4 and first["w"] == 1800 and "Glass: 6 mm clear" in first["specs"]
    assert not any(k in ln for ln in out["lines"] for k in ("rate", "cost_rate", "mrp", "amount"))
    assert [r["status"] for r in out["responses"]] == ["Not sent"] * 3
    # The message to a vendor names the work, never the customer.
    ctx = _do(client, "buyer", "GET", f"/vendor-rfqs/{out['id']}/context").json()
    assert "Sliding window" in ctx["message"] and "ZZ Test Customer" not in ctx["message"]
    assert "9000000099" not in ctx["message"] and "30000" not in ctx["message"]


def test_a_save_cannot_write_quotes_status_or_award(world):
    client, db = world
    out = _new(client)
    r = _do(client, "buyer", "PUT", f"/vendor-rfqs/{out['id']}", {
        "status": "Awarded", "awarded_response_id": out["responses"][0]["id"], "manufacturer_order_id": "x",
        "responses": [], "rfq_no": "RFQ-HACK", "notes": "call Monday"})
    assert r.status_code == 200, r.text
    saved = asyncio.run(db.vendor_rfqs.find_one({"id": out["id"]}))
    assert saved["status"] == "Draft" and saved["awarded_response_id"] == "" and len(saved["responses"]) == 3
    assert saved["rfq_no"] == out["rfq_no"] and saved["notes"] == "call Monday"


def test_quotes_are_worked_out_compared_and_only_the_chosen_one_becomes_an_order(world):
    client, db = world
    out = _new(client)
    rid = out["id"]
    a, b, c = (r["id"] for r in out["responses"])
    l1, l2 = (ln["id"] for ln in out["lines"])
    sent = _do(client, "buyer", "POST", f"/vendor-rfqs/{rid}/vendors/{a}/sent", {"via": "WhatsApp"}).json()
    assert sent["status"] == "Sent" and sent["responses"][0]["status"] == "Requested"
    got = _quote(client, rid, a, rates={l1: 20000, l2: 50000}, tax_rate=18, billing_pct=50, vendor_ref="AF-1",
                 lead_time_days=20, valid_until="2099-01-01")
    va = got["responses"][0]
    assert va["actual_amount"] == 130000 and va["tax_amount"] == 11700 and va["final_total"] == 141700
    assert got["status"] == "Quotes in"
    _quote(client, rid, b, actual_amount=120000, tax_rate=18, lead_time_days=30)
    cmp_ = _do(client, "viewer", "GET", f"/vendor-rfqs/{rid}/context").json()["comparison"]
    totals = {v["id"]: v["final_total"] for v in cmp_["vendors"]}
    assert totals == {a: 141700, b: 141600}
    assert cmp_["lowest_id"] == b and cmp_["fastest_id"] == a      # the cheapest needn't be the one chosen
    assert cmp_["lines"][0]["rates"][a] == 20000 and cmp_["lines"][0]["lowest"] == 20000
    # A viewer can read but not choose.
    assert _do(client, "viewer", "POST", f"/vendor-rfqs/{rid}/award", {"response_id": a}).status_code == 403
    # A vendor who hasn't quoted can't be chosen.
    assert _do(client, "buyer", "POST", f"/vendor-rfqs/{rid}/award", {"response_id": c}).status_code == 409
    res = _do(client, "buyer", "POST", f"/vendor-rfqs/{rid}/award", {"response_id": a})
    assert res.status_code == 200, res.text
    body = res.json()
    order = asyncio.run(db.manufacturer_orders.find_one({"id": body["order"]["id"]}, {"_id": 0}))
    assert order["vendor_id"] == "v1" and order["actual_amount"] == 130000 and order["billing_pct"] == 50
    assert order["final_total"] == 141700 and order["quote_no"] == "AF-1" and order["quote_id"] == "q1"
    assert order["rfq_id"] == rid and order["status"] == "Confirmed" and order["order_code"].startswith("MO-")
    assert order["promised_date"]
    states = {r["id"]: r["status"] for r in body["rfq"]["responses"]}
    assert states == {a: "Accepted", b: "Lost", c: "No response"}
    assert body["rfq"]["status"] == "Awarded" and body["rfq"]["manufacturer_order_id"] == order["id"]
    after = _do(client, "buyer", "GET", f"/vendor-rfqs/{rid}/context").json()["comparison"]
    assert after["vendors"][0]["id"] == a and after["lowest_id"] == a      # a lost quote is never "lowest" any more
    # Once only.
    assert _do(client, "buyer", "POST", f"/vendor-rfqs/{rid}/award", {"response_id": b}).status_code == 409
    assert _do(client, "buyer", "PUT", f"/vendor-rfqs/{rid}/vendors/{b}/quote", {"actual_amount": 1}).status_code == 409
    assert asyncio.run(db.manufacturer_orders.count_documents({})) == 1
    # The quotation's own requests are listed by it.
    listed = _do(client, "sales", "GET", "/vendor-rfqs?quote_id=q1")
    assert listed.status_code == 403                     # no Vendor Orders grant: no vendor prices
    assert [x["id"] for x in _do(client, "boss", "GET", "/vendor-rfqs?quote_id=q1").json()] == [rid]


def test_declined_expired_and_closing_without_an_order(world):
    client, db = world
    out = _new(client, vendor_ids=["v1", "v2", "v3", "v4"])
    rid = out["id"]
    a, b, c, d = (r["id"] for r in out["responses"])
    _quote(client, rid, a, actual_amount=1000, valid_until="2020-01-01")
    _quote(client, rid, b, actual_amount=2000)
    assert _do(client, "buyer", "POST", f"/vendor-rfqs/{rid}/vendors/{c}/decline", {"reason": "No capacity"}).status_code == 200
    read = _do(client, "buyer", "GET", f"/vendor-rfqs/{rid}/context").json()
    assert {r["id"]: r["status"] for r in read["rfq"]["responses"]}[a] == "Expired"
    assert read["comparison"]["lowest_id"] == b          # an expired quote isn't the best on offer
    # Choosing an expired quote needs a confirmation.
    assert _do(client, "buyer", "POST", f"/vendor-rfqs/{rid}/award", {"response_id": a}).status_code == 409
    closed = _do(client, "buyer", "POST", f"/vendor-rfqs/{rid}/close", {"reason": "Customer dropped"}).json()
    assert closed["status"] == "Closed" and closed["closed_reason"] == "Customer dropped"
    assert {r["id"]: r["status"] for r in closed["responses"]} == {a: "Expired", b: "Lost", c: "Declined",
                                                                     d: "No response"}
    assert asyncio.run(db.manufacturer_orders.count_documents({})) == 0


def test_an_expired_quote_can_be_chosen_once_confirmed(world):
    client, db = world
    out = _new(client, vendor_ids=["v1"])
    a = out["responses"][0]["id"]
    _quote(client, out["id"], a, actual_amount=5000, valid_until="2020-01-01")
    r = _do(client, "buyer", "POST", f"/vendor-rfqs/{out['id']}/award", {"response_id": a, "accept_expired": True})
    assert r.status_code == 200, r.text
    assert r.json()["rfq"]["responses"][0]["status"] == "Accepted"


def test_vendors_added_removed_and_supplier_names_hidden(world):
    client, _ = world
    out = _new(client, vendor_ids=["v1"])
    rid = out["id"]
    added = _do(client, "buyer", "POST", f"/vendor-rfqs/{rid}/vendors", {"vendor_ids": ["v1", "v2"]}).json()
    assert [r["vendor_code"] for r in added["responses"]] == ["VEN-001", "VEN-002"]      # v1 not twice
    assert all("vendor_name" not in r for r in added["responses"])                        # buyer: no supplier names
    boss = _do(client, "boss", "GET", f"/vendor-rfqs/{rid}/context").json()
    assert boss["rfq"]["responses"][0]["vendor_name"] == "ZZ Vendor 1"
    assert _do(client, "buyer", "POST", f"/vendor-rfqs/{rid}/vendors", {"vendor_ids": ["vx"]}).status_code == 400
    v2 = added["responses"][1]["id"]
    _quote(client, rid, v2, actual_amount=100)
    assert _do(client, "buyer", "DELETE", f"/vendor-rfqs/{rid}/vendors/{v2}").status_code == 409
    v1 = added["responses"][0]["id"]
    left = _do(client, "buyer", "DELETE", f"/vendor-rfqs/{rid}/vendors/{v1}").json()
    assert [r["vendor_code"] for r in left["responses"]] == ["VEN-002"]


def test_another_company_cannot_see_or_touch_a_request(world):
    client, _ = world
    out = _new(client)
    rid, a = out["id"], out["responses"][0]["id"]
    assert _do(client, "outsider", "GET", f"/vendor-rfqs/{rid}/context").status_code == 404
    assert _do(client, "outsider", "GET", "/vendor-rfqs").json() == []
    assert _do(client, "outsider", "PUT", f"/vendor-rfqs/{rid}/vendors/{a}/quote", {"actual_amount": 1}).status_code == 404
    assert _do(client, "outsider", "POST", f"/vendor-rfqs/{rid}/award", {"response_id": a}).status_code == 404
    # Nor link another company's quotation or vendor.
    r = _do(client, "outsider", "POST", "/vendor-rfqs", {"title": "x", "quote_id": "q1"})
    assert r.status_code == 400


def test_a_line_a_vendor_priced_cannot_be_dropped(world):
    client, _ = world
    out = _new(client, vendor_ids=["v1"])
    l1 = out["lines"][0]["id"]
    _quote(client, out["id"], out["responses"][0]["id"], rates={l1: 100})
    r = _do(client, "buyer", "PUT", f"/vendor-rfqs/{out['id']}", {"lines": out["lines"][1:]})
    assert r.status_code == 409


def test_close_responses_and_order_payload_pure():
    resp = [{"id": "a", "status": "Received", "valid_until": "2099-01-01"}, {"id": "b", "status": "Requested"},
            {"id": "c", "status": "Declined"}, {"id": "d", "status": "Received", "valid_until": "2000-01-01"}]
    out = {r["id"]: r["status"] for r in rfq.close_responses(resp, "a", today="2026-11-21")}
    assert out == {"a": "Accepted", "b": "No response", "c": "Declined", "d": "Expired"}
    p = rfq.order_payload({"id": "r", "rfq_no": "RFQ-1", "required_by": "2027-01-05", "lines": []},
                          {"vendor_id": "v", "lead_time_days": 0, "actual_amount": 10}, today="2026-11-21")
    assert p["promised_date"] == "2027-01-05" and p["status"] == "Confirmed"
    p = rfq.order_payload({"id": "r", "lines": []}, {"vendor_id": "v", "lead_time_days": 10}, today="2026-11-21")
    assert p["promised_date"] == "2026-12-01"


def test_a_changed_quantity_reprices_the_vendors_quotes(world):
    client, db = world
    out = _new(client, vendor_ids=["v1"])
    l1, l2 = out["lines"]
    a = out["responses"][0]["id"]
    _quote(client, out["id"], a, rates={l1["id"]: 100, l2["id"]: 50}, tax_rate=0)       # 4×100 + 1×50
    r = _do(client, "buyer", "PUT", f"/vendor-rfqs/{out['id']}", {"lines": [l1, {**l2, "qty": 10}]})
    assert r.status_code == 200, r.text
    assert r.json()["responses"][0]["actual_amount"] == 900
    award = _do(client, "buyer", "POST", f"/vendor-rfqs/{out['id']}/award", {"response_id": a}).json()
    order = asyncio.run(db.manufacturer_orders.find_one({"id": award["order"]["id"]}))
    assert order["actual_amount"] == 900


def test_only_the_award_links_an_order_to_a_request(world):
    client, db = world
    out = _new(client, vendor_ids=["v1"])
    r = _do(client, "buyer", "POST", "/manufacturer-orders",
            {"vendor_id": "v2", "actual_amount": 10, "site_location": "ZZ", "rfq_id": out["id"]})
    assert r.status_code == 200, r.text
    assert asyncio.run(db.manufacturer_orders.find_one({"id": r.json()["id"]}))["rfq_id"] == ""


def test_an_awarded_request_cannot_be_deleted(world):
    client, db = world
    draft = _new(client, vendor_ids=["v2"])
    assert _do(client, "boss", "DELETE", f"/vendor-rfqs/{draft['id']}").status_code == 200       # an open one can go
    out = _new(client, vendor_ids=["v1"])
    _quote(client, out["id"], out["responses"][0]["id"], actual_amount=10)
    _do(client, "buyer", "POST", f"/vendor-rfqs/{out['id']}/award", {"response_id": out["responses"][0]["id"]})
    assert _do(client, "boss", "DELETE", f"/vendor-rfqs/{out['id']}").status_code == 409
    assert asyncio.run(db.vendor_rfqs.count_documents({"id": out["id"]})) == 1
