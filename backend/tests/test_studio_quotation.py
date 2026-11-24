"""Architect Studio, Request Quotation: a moodboard becomes a DRAFT quote through the existing quote engine.

HTTP-level, in-memory database, synthetic products and customers only. Covers the three divisions, missing or
invalid customer / project links, authorisation and cross-record manipulation, repeats and concurrent requests
(one quote, ever), protection of approved / issued quotes, estimator and pricing flags, rollback of a failed
hand-off, and that no landing cost, vendor or margin reaches a response."""
import asyncio
import json
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
import studio  # noqa: E402
from test_architect_studio import (  # noqa: E402,F401  (the fixtures and helpers of the Studio suite)
    NOW, SECRET_COST, SECRET_VENDOR, STRICT_ROLES, TENANT, _add, _board, _do, world,
)

STRICT_ROLES = True
LEAKS = (SECRET_VENDOR, "VEN-9", "SUP-77", "12345.0", "match_key")


def _ready(client, who="rep1", skus=("MV-0001",), **extra):
    """A board linked to customer c1 and project p1 (rep1 is that project's engineer) holding `skus`."""
    b = _board(client, who, customer_id="c1", project_id="p1", **extra)
    for s in skus:
        _add(client, b["id"], s, who)
    return b["id"]


def _request(client, bid, who="rep1", body=None):
    return _do(client, who, "POST", f"/api/moodboards/{bid}/request-quotation", body or {})


def _quotes(db):
    return asyncio.run(db.quotes.find({}, {"_id": 0}).to_list(100))


def _lines(db, qid):
    return asyncio.run(db.quote_lines.find({"quote_id": qid}, {"_id": 0}).to_list(100))


def test_a_furniture_board_becomes_a_priced_draft_with_its_links(world):
    client, db = world
    b = _board(client, customer_id="c1", project_id="p1")
    item = _add(client, b["id"], "MV-0001", variant={"finish": "Matt", "colour": "Walnut"}, note="Seats six")
    r = _request(client, b["id"])
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["created"] is True and out["division"] == "Furniture"
    q = out["quote"]
    assert q["quote_no"] and q["status"] == "Draft" and q["needs_estimator"] is False and q["needs_pricing"] is False
    [row] = _quotes(db)
    assert row["id"] == q["id"] and row["customer_id"] == "c1" and row["project_id"] == "p1" and row["customer"] == "Test Customer One"
    assert row["division"] == "Furniture" and row["moodboard_id"] == b["id"] and row["by_user"] == "Rep One"
    assert row["stage"] == "Quoted" and row["approval"] in ("", None) and row["valid_until"]          # the engine's own defaults
    [line] = _lines(db, q["id"])
    assert line["sku"] == "MV-0001" and line["price_auto"] is True and line["qty"] == 1
    assert "Oak Dining Table" in line["description"] and "1800 × 900 mm" in line["description"] and "Finish: Matt" in line["description"]
    assert line["rate"] == 31200.0                       # priced by the engine (stock price, before GST), not by the Studio
    assert row["subtotal"] > 0 and row["priced_by_lines"] is True
    # The board knows its quote and the quote knows its board; the board's own contents are untouched.
    view = _do(client, "rep1", "GET", f"/api/moodboards/{b['id']}").json()
    [req] = view["quote_requests"]
    assert req["division"] == "Furniture" and req["quote"]["id"] == q["id"] and req["quote"]["openable"] is True
    assert req["quote"]["board_changed"] is False
    assert [i["id"] for i in view["items"]] == [item["item_id"]] and view["items"][0]["note"] == "Seats six" and view["revision"] == 2
    assert "quote_links" not in view and "quote_claims" not in view
    wk = _do(client, "rep1", "GET", f"/api/quotes/{q['id']}/workspace").json()
    assert wk["quote"]["moodboard_id"] == b["id"] and wk["quote"]["studio_review"]["reasons"]
    kinds = {(a["entity"], a["action"]) for a in asyncio.run(db.activities.find({}, {"_id": 0}).to_list(50))}
    assert ("quote", "create") in kinds and ("moodboard", "request_quotation") in kinds           # audit trail, existing convention


def test_a_map_board_uses_the_same_engine(world):
    client, db = world
    bid = _ready(client, skus=("MV-0003",))
    out = _request(client, bid).json()
    assert out["division"] == "MAP" and out["quote"]["needs_estimator"] is False
    [row] = _quotes(db)
    [line] = _lines(db, row["id"])
    assert row["division"] == "MAP" and line["price_auto"] is True and line["rate"] > 0


def test_a_doors_and_windows_board_is_flagged_for_the_estimator_and_not_priced(world):
    client, db = world
    bid = _ready(client, skus=("MV-0002",))
    out = _request(client, bid).json()
    q = out["quote"]
    assert out["division"] == "D&W" and q["needs_estimator"] is True and q["needs_pricing"] is True
    assert any("estimator" in x for x in q["reasons"])
    [line] = _lines(db, q["id"])
    assert line["rate"] == 0 and not line.get("price_auto") and not line.get("w") and not line.get("h") and not line.get("specs")
    assert not line.get("cost_rate") and not line.get("rate_auto")                    # nothing invented: no size, series, glass or price
    [row] = _quotes(db)
    assert row["studio_review"]["needs_estimator"] is True and row["subtotal"] == 0
    assert row["tax_pct"] is not None


def test_a_product_without_a_catalogue_price_is_marked_for_pricing(world):
    client, db = world
    asyncio.run(db.virtual_items.insert_one({"id": "vi9", "tenant_id": TENANT, "sku": "MV-0009", "name": "Unpriced Bench", "division": "Furniture",
                                             "category": "Seating", "status": "Active", "images": [], "thumb": ""}))
    bid = _ready(client, skus=("MV-0009",))
    q = _request(client, bid).json()["quote"]
    assert q["needs_pricing"] is True and any("MV-0009" in x for x in q["reasons"])
    [line] = _lines(db, q["id"])
    assert line["rate"] == 0 and not line.get("price_auto")


def test_a_board_across_divisions_asks_which_quotation_and_makes_one_per_division(world):
    client, db = world
    bid = _ready(client, skus=("MV-0001", "MV-0003", "MV-0002"))
    r = _request(client, bid)
    assert r.status_code == 400 and r.json()["detail"]["divisions"] == ["D&W", "Furniture", "MAP"]
    assert _quotes(db) == []
    assert _request(client, bid, body={"division": "Aluminium"}).status_code == 400            # no such group on this board
    furn = _request(client, bid, body={"division": "Furniture"}).json()
    mapq = _request(client, bid, body={"division": "map"}).json()
    assert furn["quote"]["id"] != mapq["quote"]["id"] and len(_quotes(db)) == 2
    assert [l["sku"] for l in _lines(db, furn["quote"]["id"])] == ["MV-0001"]                  # only that division's products
    again = _request(client, bid, body={"division": "Furniture"}).json()
    assert again["created"] is False and again["quote"]["id"] == furn["quote"]["id"] and len(_quotes(db)) == 2
    reqs = {x["division"]: x for x in _do(client, "rep1", "GET", f"/api/moodboards/{bid}").json()["quote_requests"]}
    assert reqs["Furniture"]["quote"] and reqs["MAP"]["quote"] and reqs["D&W"]["quote"] is None


def test_validation_failures_explain_themselves_and_leave_the_board_alone(world):
    client, db = world
    empty = _board(client, customer_id="c1")
    r = _request(client, empty["id"])
    assert r.status_code == 400 and "at least one product" in r.json()["detail"]
    nocust = _board(client)
    _add(client, nocust["id"], "MV-0001")
    r = _request(client, nocust["id"])
    assert r.status_code == 400 and "Link a customer" in r.json()["detail"]
    assert _quotes(db) == []
    # fix it and retry: the same board works, with its contents as they were
    assert _do(client, "rep1", "PUT", f"/api/moodboards/{nocust['id']}", {"customer_id": "c1", "expected_revision": 2}).status_code == 200
    assert _request(client, nocust["id"]).status_code == 200 and len(_quotes(db)) == 1
    assert len(_do(client, "rep1", "GET", f"/api/moodboards/{nocust['id']}").json()["items"]) == 1


def test_a_withdrawn_product_blocks_the_request_with_its_code(world):
    client, db = world
    bid = _ready(client, skus=("MV-0001", "MV-0005"))
    asyncio.run(db.virtual_items.update_one({"sku": "MV-0005"}, {"$set": {"status": "Archived"}}))
    r = _request(client, bid)
    assert r.status_code == 400 and "MV-0005" in r.json()["detail"]["message"] and r.json()["detail"]["unavailable"] == ["MV-0005"]
    assert _quotes(db) == []


def test_a_customer_deleted_after_linking_is_refused_not_guessed(world):
    client, db = world
    bid = _ready(client)
    asyncio.run(db.customers.delete_one({"id": "c1"}))
    r = _request(client, bid)
    assert r.status_code == 404 and "Can't request a quotation" in r.json()["detail"] and _quotes(db) == []


def test_a_caller_who_cannot_open_the_linked_project_cannot_quote_against_it(world):
    client, db = world
    bid = _ready(client)                                                        # rep1's board, project p1
    asyncio.run(db.projects.update_one({"id": "p1"}, {"$set": {"assigned_engineer": "Rep Two", "created_by": "rep2"}}))
    r = _request(client, bid)                                                   # rep1 is no longer on that project (F22)
    assert r.status_code == 404 and "Can't request a quotation" in r.json()["detail"] and _quotes(db) == []
    r = _do(client, "mgr", "POST", f"/api/moodboards/{bid}/request-quotation", {})       # a Role with quotes but no projects grant
    assert r.status_code in (403, 404) and _quotes(db) == []


def test_ids_in_the_request_cannot_redirect_the_quote(world):
    client, db = world
    bid = _ready(client)
    r = _request(client, bid, body={"customer_id": "c2", "project_id": "p2", "customer": "Someone Else", "by_user": "Rep Two", "division": "Furniture",
                                    "stage": "Adv Received", "status": "Won", "approval": "approved", "value": 1})
    assert r.status_code == 200
    [row] = _quotes(db)
    assert row["customer_id"] == "c1" and row["project_id"] == "p1" and row["customer"] == "Test Customer One" and row["by_user"] == "Rep One"
    assert row["stage"] == "Quoted" and row["status"] == "Draft" and row["approval"] in ("", None) and row["value"] != 1


def test_only_people_who_may_create_quotes_on_boards_in_their_scope_can_request(world):
    client, db = world
    bid = _ready(client)
    plain = _board(client, customer_id="c1")                                   # no project: only the Quotes grant is in question
    _add(client, plain["id"], "MV-0001")
    assert _do(client, "viewer", "GET", f"/api/moodboards/{plain['id']}").status_code == 200   # the viewer can see this board...
    assert _request(client, plain["id"], "viewer").status_code == 403          # ...but may not create a quote from it
    assert _request(client, bid, "leadsonly").status_code == 403
    assert _request(client, bid, "stockonly").status_code == 403
    assert _request(client, bid, "legacy").status_code == 403                   # no Role: closed (F14)
    assert _request(client, bid, "rep2").status_code == 404                     # another rep's board is not even visible
    assert _request(client, bid, "outsider").status_code == 404                 # another company
    assert _request(client, "no-such-board").status_code == 404
    assert _quotes(db) == []
    assert _request(client, bid, "mgr").status_code in (200, 403, 404)          # whichever, never a second company's quote
    view_only = _do(client, "viewer", "POST", "/api/moodboards", {"name": "x"})
    assert view_only.status_code == 403


def test_repeating_the_request_returns_the_same_quote(world):
    client, db = world
    bid = _ready(client)
    first = _request(client, bid).json()
    second = _request(client, bid).json()
    third = _request(client, bid).json()
    assert first["created"] is True and second["created"] is False and third["created"] is False
    assert first["quote"]["id"] == second["quote"]["id"] == third["quote"]["id"]
    assert len(_quotes(db)) == 1 and len(_lines(db, first["quote"]["id"])) == 1


def test_simultaneous_requests_make_exactly_one_quote(world, monkeypatch):
    client, db = world
    bid = _ready(client)
    for coll in (db.quotes, db.quote_lines, db.moodboards):                     # a real database answers after the loop has moved on
        for name in ("insert_one", "update_one", "find_one"):
            real = getattr(type(coll), name)

            async def slow(self, *a, _real=real, **k):
                await asyncio.sleep(0)
                return await _real(self, *a, **k)

            monkeypatch.setattr(type(coll), name, slow)
    user = {"id": "rep1", "tenant_id": TENANT, "role": "user", "role_id": "r-own", "name": "Rep One", "username": "rep1"}

    async def five():
        return await asyncio.gather(*[server.request_quotation(bid, {}, user=user) for _ in range(5)], return_exceptions=True)

    results = asyncio.run(five())
    ok = [r for r in results if isinstance(r, dict)]
    assert ok and all(r["quote"]["id"] == ok[0]["quote"]["id"] for r in ok)
    assert sum(1 for r in ok if r["created"]) == 1
    assert all(isinstance(r, (dict, HTTPException)) for r in results) and all(r.status_code == 409 for r in results if isinstance(r, HTTPException))
    assert len(_quotes(db)) == 1 and len(_lines(db, ok[0]["quote"]["id"])) == 1
    assert sorted(q["quote_no"] for q in _quotes(db)) == [ok[0]["quote"]["quote_no"]]


def test_two_boards_asking_together_get_different_quote_numbers(world, monkeypatch):
    client, db = world
    a, b = _ready(client), _ready(client)
    real = type(db.quotes).insert_one

    async def slow(self, *x, **k):
        await asyncio.sleep(0)
        return await real(self, *x, **k)

    monkeypatch.setattr(type(db.quotes), "insert_one", slow)
    user = {"id": "rep1", "tenant_id": TENANT, "role": "user", "role_id": "r-own", "name": "Rep One", "username": "rep1"}

    async def both():
        return await asyncio.gather(server.request_quotation(a, {}, user=user), server.request_quotation(b, {}, user=user))

    asyncio.run(both())
    nos = [q["quote_no"] for q in _quotes(db)]
    assert len(nos) == 2 and len(set(nos)) == 2


def test_a_crash_after_the_quote_was_made_is_adopted_not_duplicated(world):
    client, db = world
    bid = _ready(client)
    first = _request(client, bid).json()["quote"]
    # simulate dying before the link was written: no link, a stale claim, the quote already there
    asyncio.run(db.moodboards.update_one({"id": bid}, {"$unset": {"quote_links": ""},
                                                       "$set": {"quote_claims": {"Furniture": {"token": "dead", "at": "2020-01-01T00:00:00+00:00"}}}}))
    again = _request(client, bid).json()
    assert again["quote"]["id"] == first["id"] and len(_quotes(db)) == 1 and len(_lines(db, first["id"])) == 1
    # a FRESH claim by someone else is respected: we wait, then refuse rather than double up
    asyncio.run(db.moodboards.update_one({"id": bid}, {"$unset": {"quote_links": ""},
                                                       "$set": {"quote_claims": {"Furniture": {"token": "busy", "at": server.now_iso()}}}}))
    r = _request(client, bid)
    assert r.status_code == 409 and "already being made" in r.json()["detail"]["message"] and len(_quotes(db)) == 1


def test_a_failed_hand_off_leaves_no_half_made_quote_and_can_be_retried(world, monkeypatch):
    client, db = world
    bid = _ready(client, skus=("MV-0001", "MV-0005"))
    real = server.normalize_quote_line
    calls = {"n": 0}

    async def flaky(doc, existing, user):
        calls["n"] += 1
        if calls["n"] == 2:
            raise HTTPException(status_code=400, detail="Line refused for the test")
        return await real(doc, existing, user)

    monkeypatch.setattr(server, "normalize_quote_line", flaky)
    r = _request(client, bid)
    assert r.status_code == 400 and "Line refused" in r.json()["detail"]
    assert _quotes(db) == [] and asyncio.run(db.quote_lines.count_documents({})) == 0
    board = asyncio.run(db.moodboards.find_one({"id": bid}))
    assert not board.get("quote_claims") and not board.get("quote_links") and len(board["items"]) == 2
    monkeypatch.setattr(server, "normalize_quote_line", real)
    ok = _request(client, bid)
    assert ok.status_code == 200 and len(_quotes(db)) == 1 and len(_lines(db, ok.json()["quote"]["id"])) == 2


@pytest.mark.parametrize("change", [{"approval": "approved", "approved_by": "Boss"}, {"stage": "Adv Received", "status": "Won"},
                                    {"status": "Sent", "stage": "Design & Lock"}, {"approval": "pending"}])
def test_an_approved_issued_or_won_quote_is_never_touched(world, change):
    client, db = world
    bid = _ready(client)
    first = _request(client, bid).json()["quote"]
    asyncio.run(db.quotes.update_one({"id": first["id"]}, {"$set": change}))
    before = (_quotes(db), _lines(db, first["id"]))
    _add(client, bid, "MV-0003")                                               # the board moves on (still one Furniture product)
    _add(client, bid, "MV-0005")
    view = _do(client, "rep1", "GET", f"/api/moodboards/{bid}").json()
    furn = next(x for x in view["quote_requests"] if x["division"] == "Furniture")
    assert furn["quote"]["id"] == first["id"] and furn["quote"]["board_changed"] is True      # told it is out of step, not re-synced
    again = _request(client, bid, body={"division": "Furniture"}).json()
    assert again["created"] is False and again["quote"]["id"] == first["id"]
    assert (_quotes(db), _lines(db, first["id"])) == before                    # not one field or line changed
    assert len(_quotes(db)) == 1


def test_a_lost_or_deleted_quote_may_be_requested_again_and_history_is_kept(world):
    client, db = world
    bid = _ready(client)
    first = _request(client, bid).json()["quote"]
    asyncio.run(db.quotes.update_one({"id": first["id"]}, {"$set": {"stage": "Lost", "status": "Lost"}}))
    second = _request(client, bid).json()
    assert second["created"] is True and second["quote"]["id"] != first["id"] and len(_quotes(db)) == 2
    asyncio.run(db.quotes.delete_one({"id": second["quote"]["id"]}))
    third = _request(client, bid).json()
    assert third["created"] is True and third["quote"]["id"] not in (first["id"], second["quote"]["id"])
    board = asyncio.run(db.moodboards.find_one({"id": bid}))
    assert [h["quote_id"] for h in board["quote_history"]] == [first["id"], second["quote"]["id"]]


def test_board_edits_after_the_hand_off_do_not_rewrite_the_draft(world):
    client, db = world
    bid = _ready(client)
    q = _request(client, bid).json()["quote"]
    before = _lines(db, q["id"])
    _do(client, "rep1", "PUT", f"/api/moodboards/{bid}", {"notes": "Changed after", "expected_revision": 3 - 1})
    _add(client, bid, "MV-0005")
    assert _lines(db, q["id"]) == before
    dup = _do(client, "rep1", "POST", f"/api/moodboards/{bid}/duplicate", {}).json()
    assert dup["quote_requests"][0]["quote"] is None                          # a copy does not inherit the link


def test_no_landing_cost_vendor_or_margin_reaches_any_response_or_the_pdf(world):
    client, db = world
    bid = _ready(client, skus=("MV-0001", "MV-0003", "MV-0002"))
    texts = [_request(client, bid, body={"division": d}).text for d in ("Furniture", "MAP", "D&W")]
    texts.append(_do(client, "rep1", "GET", f"/api/moodboards/{bid}").text)
    for q in _quotes(db):
        texts.append(_do(client, "rep1", "GET", f"/api/quotes/{q['id']}/workspace").text)
        texts.append(json.dumps(_lines(db, q["id"])))
    for t in texts:
        for needle in LEAKS:
            assert needle not in t, needle
    pdf = _do(client, "rep1", "GET", f"/api/moodboards/{bid}/pdf?prices=true")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert SECRET_VENDOR.encode() not in pdf.content and b"12345.0" not in pdf.content
    for l in [l for q in _quotes(db) for l in _lines(db, q["id"])]:
        assert not l.get("cost_rate")


def test_the_plan_is_pure_and_never_invents_a_price_or_a_size():
    items = [{"sku": "A", "name": "Door", "division": "D&W", "variant": {"finish": "Black"}, "note": "n"}]
    plan = studio.quote_plan(items, {"A": {"sku": "A", "mrp": 5000, "dimensions": "900 × 2100"}}, "D&W")
    [line] = plan["lines"]
    assert "price_auto" not in line and "mrp" not in line and "w" not in line and "rate" not in line
    assert plan["needs_estimator"] and plan["needs_pricing"] and plan["notes"] == ["A: n"]
    assert all(k not in line for k in ("cost", "cost_rate", "vendor", "markup", "margin"))


def test_a_customer_who_shares_only_their_name_gets_a_quotation_without_a_phone(world):
    """Architects' customers sometimes won't give a phone number: the board takes the name only, and the draft
    quotation carries that name with no phone and no customer record (none is made without a number)."""
    client, db = world
    b = _board(client)
    _add(client, b["id"], "MV-0001")
    r = _do(client, "rep1", "PUT", f"/api/moodboards/{b['id']}", {"customer_name": "  Mrs  Rao ", "expected_revision": 2})
    assert r.status_code == 200, r.text
    view = r.json()
    assert view["customer_name"] == "Mrs Rao" and view["customer_id"] == ""
    customers_before = asyncio.run(db.customers.count_documents({}))
    out = _request(client, b["id"])
    assert out.status_code == 200, out.text
    [row] = _quotes(db)
    assert row["customer"] == "Mrs Rao" and row["phone"] == "" and row["customer_id"] == "" and row["project_id"] == ""
    assert any("no phone number" in x["text"] for x in row["log"])
    assert asyncio.run(db.customers.count_documents({})) == customers_before
    pdf = _do(client, "rep1", "GET", f"/api/quotes/{row['id']}/pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"


def test_a_typed_name_is_checked_and_linking_a_customer_replaces_it(world):
    client, db = world
    b = _board(client)
    _add(client, b["id"], "MV-0001")
    bad = _do(client, "rep1", "PUT", f"/api/moodboards/{b['id']}", {"customer_name": "<script>", "expected_revision": 2})
    assert bad.status_code == 400 and "Customer name" in bad.json()["detail"]
    ok = _do(client, "rep1", "PUT", f"/api/moodboards/{b['id']}", {"customer_name": "Mr Reddy", "expected_revision": 2}).json()
    linked = _do(client, "rep1", "PUT", f"/api/moodboards/{b['id']}",
                 {"customer_id": "c1", "project_id": "", "expected_revision": ok["revision"]}).json()
    assert linked["customer_id"] == "c1" and linked["customer_name"] == "Test Customer One"
    cleared = _do(client, "rep1", "PUT", f"/api/moodboards/{b['id']}",
                  {"customer_id": "", "project_id": "", "expected_revision": linked["revision"]}).json()
    assert cleared["customer_name"] == "" and _request(client, b["id"]).status_code == 400
