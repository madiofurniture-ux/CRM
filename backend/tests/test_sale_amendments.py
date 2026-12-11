"""Amending a sales order after its quotation was converted (sale_amendments.py, docs/SALE_AMENDMENTS.md): lines,
quantities and prices change on the order with a record of each amendment; the value, GST and balance, the stock held,
a draft invoice, the project's value and unapproved incentives follow; issued invoices, delivered quantities, money
already received and roles stop what they must. Synthetic data."""
import asyncio
import itertools
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import lifecycle as lc  # noqa: E402
import sale_amendments as amx  # noqa: E402
import server  # noqa: E402

STRICT_ROLES = True
ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
REP = {"id": "u5", "tenant_id": "madio", "name": "Ravi", "role": "user", "username": "ravi", "role_id": "r-rep"}
MANAGER = {**REP, "id": "u6", "name": "Meena", "username": "meena", "special_access": ["amend_sales"]}
VIEWER = {**REP, "id": "u7", "name": "Vik", "username": "vik", "role_id": "r-view", "special_access": ["amend_sales"]}


def _perm(module, scope="all", **k):
    return {"module": module, "view": True, "create": False, "edit": False, "delete": False, "approve": False,
            "export": False, "scope": scope, **k}


def run(c):
    return asyncio.run(c)


LINES = [
    {"id": "ln1", "description": "Sofa 3 seater", "sku": "SOFA-1", "qty": 2, "rate": 40000, "unit": "Nos",
     "behavior": "stocked_furniture", "amount": 80000},
    {"id": "ln2", "description": "Coffee table", "qty": 1, "rate": 20000, "unit": "Nos", "amount": 20000},
]


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    db = AsyncMongoMockClient()["sale_amend"]
    monkeypatch.setattr(server, "db", db)
    run(db.roles.insert_one(server.tenancy.stamp({"id": "r-rep", "name": "Rep", "permissions": [
        _perm("sales", edit=True), _perm("quotes")]}, "roles", ADMIN)))
    run(db.roles.insert_one(server.tenancy.stamp({"id": "r-view", "name": "Viewer", "permissions": [
        _perm("sales")]}, "roles", ADMIN)))
    rows = [
        ("sales", {"id": "S1", "sale_no": "SO-2612-01", "customer": "Anita Rao", "quote_id": "Q1",
                   "quote_ref": "AF-2612-240", "division": "Furniture", "date": "2026-12-01", "by_user": "Ravi",
                   "value": 118000, "paid": 20000, "balance": 98000, "tax_total": 18000, "status": "PARTIAL",
                   "stage": "Confirmed", "line_items": [dict(l) for l in LINES]}),
        ("quotes", {"id": "Q1", "quote_no": "AF-2612-240", "customer": "Anita Rao", "by_user": "Ravi",
                    "division": "Furniture", "date": "2026-11-28", "grand_total": 118000, "tax_total": 18000,
                    "tax_pct": 18, "discount": 0, "transport": 0, "stage": "Won"}),
        ("projects", {"id": "P1", "project_no": "PRJ-0012", "customer": "Anita Rao", "sale_id": "S1",
                      "value": 118000, "division": "Furniture", "incentive_total": 2360}),
        ("commission_payouts", {"id": "CP1", "project_id": "P1", "payee": "Ravi", "payee_type": "user",
                                "base_amount": 118000, "rate_pct": 1, "flat_amount": 0, "commission_amount": 1180,
                                "status": "Earned"}),
        ("commission_payouts", {"id": "CP2", "project_id": "P1", "payee": "Arch", "payee_type": "architect",
                                "base_amount": 118000, "rate_pct": 1, "flat_amount": 0, "commission_amount": 1180,
                                "status": "Approved"}),
        ("inventory", {"id": "INV-SOFA", "sku": "SOFA-1", "name": "Sofa 3 seater", "qty": 10, "status": "In Stock"}),
        ("stock_movements", {"id": "M1", "type": "Reservation", "product_id": "SOFA-1", "qty": 2,
                             "ref_sale_id": "S1", "movement_no": "MV-1"}),
    ]
    for coll, doc in rows:
        run(db[coll].insert_one(server.tenancy.stamp(dict(doc), coll, ADMIN)))
    return db


def _lines(*changes):
    """The order's lines as the screen sends them: id and editable fields."""
    out = [{"id": l["id"], "description": l["description"], "qty": l["qty"], "rate": l["rate"]} for l in LINES]
    for c in changes:
        c(out)
    return out


def _amend(user=ADMIN, lines=None, **kw):
    body = {"lines": lines if lines is not None else _lines(), "reason": "Customer asked", **kw}
    return run(server.sale_amend("S1", body, user=user))


# ---------------------------------------------------------------- pure part

def test_lines_are_cleaned_kept_lines_keep_their_fields_and_new_ones_get_an_id():
    ids = itertools.count()
    cur = amx.keyed_lines([{"id": "a", "description": "Sofa", "qty": 2, "rate": 1000, "hsn": "9401", "mrp": 1250,
                            "discount_pct": 20, "cost_rate": 600},
                           {"description": "Table", "qty": 1, "rate": 500}], "S")
    assert cur[1]["id"] == "S:1"                        # a line with no id goes by its place, as its order item does
    out = amx.clean_lines([{"id": "a", "qty": 3, "rate": 900, "cost_rate": 1, "amount": 99},
                           {"description": "Chair", "qty": 4, "rate": 100, "cost_rate": 50}], cur,
                          lambda: f"n{next(ids)}")
    assert out[0]["hsn"] == "9401" and out[0]["qty"] == 3 and out[0]["amount"] == 2700
    assert out[0]["cost_rate"] == 600                   # a kept line's cost stays as converted, never from the screen
    assert out[0]["discount_pct"] == 28.0               # the line discount follows the new rate against list price
    assert out[1]["id"] == "n0" and out[1]["added_by_amendment"] and "cost_rate" not in out[1]
    changes = amx.diff_lines(cur, out)
    assert [(c["kind"], c["line_id"]) for c in changes] == [("changed", "a"), ("added", "n0"), ("removed", "S:1")]
    assert changes[0]["fields"]["qty"] == [2.0, 3.0]


@pytest.mark.parametrize("lines, words", [
    ([], "at least one line"),
    ([{"description": "X", "qty": 0, "rate": 1}], "above zero"),
    ([{"description": "X", "qty": 1, "rate": -1}], "negative rate"),
    ([{"qty": 1, "rate": 1}], "needs a description"),
    ("nope", "as a list"),
])
def test_unreadable_lines_are_refused_in_words(lines, words):
    with pytest.raises(amx.AmendError, match=words):
        amx.clean_lines(lines, [], lambda: "x")


def test_problems_name_delivered_quantities_and_money_received():
    after = [{"id": "a", "description": "Sofa", "qty": 1}]
    out = amx.problems(after=after, removed_ids=["b"], on_challans={"a": 2, "b": 1}, paid=5000, value_after=3000,
                       before=[{"id": "b", "description": "Table"}])
    assert any("Sofa: 2 are already on delivery challans" in p for p in out)
    assert any(p.startswith("Table: 1 already on delivery challans") for p in out)
    assert any("Record the refund first" in p for p in out)
    assert amx.problems(after=after, removed_ids=[], on_challans={}, paid=0, value_after=3000) == []


def test_line_keys_ignore_what_the_form_resends_unchanged():
    assert amx.line_keys([dict(l) for l in LINES]) == amx.line_keys(LINES)
    assert amx.line_keys([{**LINES[0], "qty": 3}, LINES[1]]) != amx.line_keys(LINES)
    assert amx.line_keys([{**LINES[0], "unit": "Set"}, LINES[1]]) != amx.line_keys(LINES)


# ---------------------------------------------------------------- the routes

def test_admin_amends_a_converted_order_and_everything_follows(_db):
    db = _db

    def more_sofas(ls):
        ls[0]["qty"] = 3

    def no_table(ls):
        del ls[1]

    def add_chair(ls):
        ls.append({"description": "Accent chair", "qty": 2, "rate": 5000})

    preview = run(server.sale_amend_preview("S1", {"lines": _lines(more_sofas, no_table, add_chair)}, user=ADMIN))
    assert preview["totals"]["subtotal"] == 130000 and preview["value_after"] == 153400
    assert preview["problems"] == [] and preview["value_before"] == 118000
    assert run(db.sale_amendments.count_documents({})) == 0              # a preview saves nothing

    out = _amend(lines=_lines(more_sofas, no_table, add_chair), base_amendment_count=0)
    sale = out["sale"]
    assert sale["value"] == 153400 and sale["tax_total"] == 23400
    assert sale["paid"] == 20000 and sale["balance"] == 133400               # the payment stays, the balance follows
    assert sale["amendment_count"] == 1 and sale["amended_by"] == "Admin"
    assert [l["description"] for l in sale["line_items"]] == ["Sofa 3 seater", "Accent chair"]
    assert sale["line_items"][0]["amount"] == 120000 and sale["line_items"][0]["behavior"] == "stocked_furniture"

    a = out["amendment"]
    assert a["amendment_no"] == 1 and a["reason"] == "Customer asked" and a["by"] == "Admin"
    assert a["before"]["value"] == 118000 and len(a["before"]["line_items"]) == 2
    assert {c["kind"] for c in a["changes"]} == {"changed", "added", "removed"}
    assert "118,000 → ₹153,400" in a["summary"]

    hist = run(server.sale_amendments_list("S1", user=ADMIN))
    assert [x["amendment_no"] for x in hist["amendments"]] == [1] and hist["can_amend"] is True

    stored = run(db.sales.find_one({"id": "S1"}))
    noted = [e for e in stored.get("log") or [] if e.get("kind") == "amendment"]
    assert len(noted) == 1 and "Reason: Customer asked" in noted[0]["text"]
    quote = run(db.quotes.find_one({"id": "Q1"}))
    assert [e["kind"] for e in quote.get("log") or []].count("amendment") == 1   # the quotation says so; its lines stay
    assert quote["grand_total"] == 118000

    # one more sofa held for the order
    held = lc.stock_reserved(run(db.stock_movements.find({"ref_sale_id": "S1"}).to_list(50)))
    assert held == {"SOFA-1": 3}

    # project value and the incentive not yet approved follow; the approved one stays as approved
    project = run(db.projects.find_one({"id": "P1"}))
    assert project["value"] == 153400
    earned, approved = (run(db.commission_payouts.find_one({"id": i})) for i in ("CP1", "CP2"))
    assert earned["base_amount"] == 153400 and earned["commission_amount"] == 1534
    assert approved["base_amount"] == 118000 and approved["commission_amount"] == 1180
    assert project["incentive_total"] == 2714


def test_fewer_pieces_release_stock(_db):
    def one_sofa(ls):
        ls[0]["qty"] = 1
    _amend(lines=_lines(one_sofa))
    held = lc.stock_reserved(run(_db.stock_movements.find({"ref_sale_id": "S1"}).to_list(50)))
    assert held == {"SOFA-1": 1}


def test_terms_can_change_and_a_draft_invoice_is_made_again(_db):
    run(_db.invoices.insert_one(server.tenancy.stamp({
        "id": "I1", "invoice_no": "INV-1", "sale_id": "S1", "status": "Draft", "date": "2026-12-03",
        "line_items": [{"description": "Sofa 3 seater", "qty": 2, "rate": 40000, "tax_pct": 18}], "total": 94400,
        "paid": 0}, "invoices", ADMIN)))
    form = run(server.sale_amend_form("S1", user=ADMIN))
    assert form["blockers"] == [] and form["draft_invoices"] == ["INV-1"]
    out = _amend(terms={"discount": 10000})
    assert out["sale"]["value"] == 106200                                 # (100000 − 10000) × 1.18
    inv = run(_db.invoices.find_one({"id": "I1"}))
    assert [l["description"] for l in inv["line_items"]] == ["Sofa 3 seater", "Coffee table"]
    assert abs(inv["total"] - 106200) < 1


def test_an_issued_invoice_stops_the_amendment(_db):
    run(_db.invoices.insert_one(server.tenancy.stamp({
        "id": "I1", "invoice_no": "INV-9", "sale_id": "S1", "status": "Sent", "total": 118000}, "invoices", ADMIN)))
    assert "INV-9" in run(server.sale_amend_form("S1", user=ADMIN))["blockers"][0]
    with pytest.raises(HTTPException) as e:
        _amend(terms={"discount": 100})
    assert e.value.status_code == 409 and "credit note" in e.value.detail


def test_delivered_pieces_and_money_received_hold(_db):
    run(_db.delivery_challans.insert_one(server.tenancy.stamp({
        "id": "DC1", "dc_no": "DC/1", "sale_id": "S1", "status": "Dispatched",
        "lines": [{"key": "ln1", "qty": 2}]}, "delivery_challans", ADMIN)))

    def one_sofa(ls):
        ls[0]["qty"] = 1
    with pytest.raises(HTTPException) as e:
        _amend(lines=_lines(one_sofa))
    assert e.value.status_code == 409 and "already on delivery challans" in e.value.detail

    def cheap(ls):
        ls[0]["rate"] = 1000
        ls[1]["rate"] = 1000
    with pytest.raises(HTTPException) as e:
        _amend(lines=_lines(cheap))
    assert "Record the refund first" in e.value.detail
    assert run(_db.sale_amendments.count_documents({})) == 0


def test_a_reason_is_needed_and_a_stale_screen_is_refused(_db):
    with pytest.raises(HTTPException) as e:
        _amend(reason="  ")
    assert e.value.status_code == 400
    _amend(terms={"discount": 100}, base_amendment_count=0)
    with pytest.raises(HTTPException) as e:
        _amend(terms={"discount": 200}, base_amendment_count=0)
    assert e.value.status_code == 409 and "Someone else amended" in e.value.detail
    with pytest.raises(HTTPException) as e:
        _amend(terms={"discount": 100})                                     # the same as now: nothing to save
    assert "Nothing has changed" in e.value.detail


def test_who_may_amend(_db):
    with pytest.raises(HTTPException) as e:
        _amend(user=REP, terms={"discount": 100})                           # Sales edit alone is not enough
    assert e.value.status_code == 403 and "Amend sales orders" in e.value.detail
    with pytest.raises(HTTPException) as e:
        _amend(user=VIEWER, terms={"discount": 100})                        # the access without Sales edit isn't
    assert e.value.status_code in (403, 404)
    out = _amend(user=MANAGER, terms={"discount": 100})
    assert out["amendment"]["by"] == "Meena"
    converter = {**REP, "special_access": ["convert_quotes"]}               # whoever may convert may amend
    out = _amend(user=converter, terms={"discount": 200})
    assert out["sale"]["amendment_count"] == 2
    assert run(server.sale_amendments_list("S1", user=REP))["can_amend"] is False


def test_edit_form_cannot_change_a_converted_orders_lines(_db):
    existing = run(_db.sales.find_one({"id": "S1"}, {"_id": 0}))
    doc = {"line_items": [dict(l) for l in LINES], "remarks": "call first"}
    run(server.normalize_sale(doc, existing, ADMIN))                       # resent unchanged: fine
    doc = {"line_items": [{**LINES[0], "qty": 5}, LINES[1]], "amendment_count": 9}
    with pytest.raises(HTTPException) as e:
        run(server.normalize_sale(doc, existing, ADMIN))
    assert e.value.status_code == 409 and "Amend order" in e.value.detail
    doc = {"amend_terms": {"discount": 1}, "amendment_count": 9}
    run(server.normalize_sale(doc, existing, ADMIN))
    assert doc == {}                                                        # amendment fields are server-owned


def test_edit_form_cannot_change_a_converted_orders_value(_db):
    existing = run(_db.sales.find_one({"id": "S1"}, {"_id": 0}))
    for user in (REP, ADMIN):                                               # even an administrator amends instead
        for field in ("value", "tax_total"):
            doc = {field: lc.money(existing.get(field)) + 1000}
            with pytest.raises(HTTPException) as e:
                run(server.normalize_sale(doc, existing, user))
            assert e.value.status_code == 409 and "Amend order" in e.value.detail
    doc = {"value": existing.get("value"), "tax_total": existing.get("tax_total"), "remarks": "call first"}
    run(server.normalize_sale(doc, existing, REP))                         # resent unchanged: fine
    typed_in = {**existing, "quote_id": "", "amendment_count": 0}           # an order typed in by hand: still editable
    doc = {"value": lc.money(existing.get("value")) + 1000}
    run(server.normalize_sale(doc, typed_in, REP))
    assert doc["value"] == lc.money(existing.get("value")) + 1000
    no_lines = {**existing, "line_items": []}                              # nothing to amend, so Edit stays the way
    doc = {"value": lc.money(existing.get("value")) + 1000}
    run(server.normalize_sale(doc, no_lines, REP))
    assert doc["value"] == lc.money(existing.get("value")) + 1000


def test_edit_form_cannot_unlink_a_converted_order_from_its_quotation(_db):
    existing = run(_db.sales.find_one({"id": "S1"}, {"_id": 0}))
    assert existing.get("quote_id")
    for new in ("", "Q-OTHER"):                                             # clearing it would lift the locks
        with pytest.raises(HTTPException) as e:
            run(server.normalize_sale({"quote_id": new}, existing, ADMIN))
        assert e.value.status_code == 409
    run(server.normalize_sale({"quote_id": existing["quote_id"]}, existing, REP))   # resent unchanged: fine


def test_a_cancelled_order_cannot_be_amended(_db):
    run(_db.sales.update_one({"id": "S1"}, {"$set": {"stage": "Cancelled"}}))
    with pytest.raises(HTTPException) as e:
        _amend(terms={"discount": 100})
    assert e.value.status_code == 409 and "cancelled" in e.value.detail
