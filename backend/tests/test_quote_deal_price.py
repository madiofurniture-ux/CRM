"""A deal closed at a round figure (docs/QUOTATIONS.md "Deal price"): the discount is worked back from the agreed
total (incl. or excl. GST), follows the lines, prints as its own line, and goes through the usual sign-off."""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import lifecycle as lc  # noqa: E402
import quote_pdf  # noqa: E402
import server  # noqa: E402

TENANT = server.DEFAULT_TENANT
ADMIN = {"id": "adm", "tenant_id": TENANT, "name": "Admin", "role": "admin", "username": "admin"}
OUTSIDER = {"id": "out", "tenant_id": "other-co", "name": "Outsider", "role": "admin", "username": "out"}


def _route(path, method="GET"):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(f"no {method} {path} route")


save_total = _route("/api/quotes/{quote_id}/save-total", "POST")
workspace = _route("/api/quotes/{quote_id}/workspace")


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    mock = AsyncMongoMockClient()["deal_price_test"]
    monkeypatch.setattr(server, "db", mock)
    return mock


async def _seed(db, division="Furniture"):
    await db.users.insert_one({**ADMIN, "pin_hash": "x"})
    await db.quotes.insert_one({"id": "Q1", "tenant_id": TENANT, "quote_no": "Q-1", "date": date.today().isoformat(),
                                "division": division, "customer": "ZZ Test", "tax_pct": 18.0, "by_user": "Admin"})
    line = {"tenant_id": TENANT, "quote_id": "Q1", "version": 1}
    await db.quote_lines.insert_many([
        {**line, "id": "l1", "description": "Sofa", "qty": 1, "rate": 400000, "created_at": "2026-11-01T10:00:00"},
        {**line, "id": "l2", "description": "Table", "qty": 1, "rate": 87654.32, "created_at": "2026-11-01T10:01:00"},
    ])


# ── the engine ──────────────────────────────────────────────────────────────

def test_incl_gst_deal_lands_on_the_figure_exactly():
    t = lc.quote_total(487654.32, 0, 18, deal_price=500000)
    assert t["grand_total"] == 500000
    assert t["value"] + t["tax_total"] + t["transport"] + t["round_off"] == pytest.approx(500000)
    assert t["discount"] == round(487654.32 - t["value"], 2)
    assert t["deal_met"] and t["deal_basis"] == "incl" and t["discount_pct"] == 0


def test_incl_gst_deal_with_gst_on_transport_and_a_rounding_division():
    t = lc.quote_total(487654.32, 0, 18, 5000, 100, tax_transport=True, round_mode="down", deal_price=499999)
    assert t["grand_total"] == 499999                  # the agreed figure is never rounded again
    assert t["transport"] == 5000
    assert t["tax_total"] == pytest.approx((t["value"] + 5000) * 0.18, abs=0.01)


def test_excl_gst_deal_is_the_value_before_gst_and_gst_is_added():
    t = lc.quote_total(487654.32, 0, 18, 2000, deal_price=400000, deal_basis="excl")
    assert t["before_tax"] == 400000 and t["value"] == 398000
    assert t["grand_total"] == 400000 + t["tax_total"]


def test_deal_above_the_lines_is_not_met_and_gives_no_discount():
    t = lc.quote_total(100000, 0, 18, deal_price=200000)
    assert t["discount"] == 0 and not t["deal_met"] and t["grand_total"] == 118000


def test_deal_replaces_a_percentage_discount():
    t = lc.quote_total(100000, 0, 18, discount_pct=50, deal_price=59000)
    assert t["discount"] == 50000 and t["grand_total"] == 59000


@pytest.mark.parametrize("sub,deal,tax", [(123456.78, 100000, 18), (99999.99, 77777, 12), (5000, 4321, 28),
                                          (250000, 200000, 0), (1, 1, 18)])
def test_deal_figures_are_exact_for_awkward_numbers(sub, deal, tax):
    t = lc.quote_total(sub, 0, tax, deal_price=deal)
    assert t["grand_total"] == deal
    assert abs(t["round_off"]) < 0.05


# ── save-total, the workspace and the printed rows ──────────────────────────

def test_save_total_stores_the_deal_and_the_worked_back_discount():
    async def go():
        db = server.db
        await _seed(db)
        out = await save_total("Q1", {"deal_price": 500000, "deal_price_basis": "incl", "transport": 0}, user=ADMIN)
        assert out["grand_total"] == 500000 and out["deal_price"] == 500000 and out["deal_price_basis"] == "incl"
        assert out["discount"] == pytest.approx(487654.32 - out["value"])
        assert out["discount_pct"] == 0
        assert out["approval"] == "pending"            # 13% off: past the 10% threshold, an admin signs it off

        # A line added: the deal stands, the discount grows.
        await db.quote_lines.insert_one({"tenant_id": TENANT, "quote_id": "Q1", "version": 1, "id": "l3",
                                         "description": "Lamp", "qty": 1, "rate": 10000,
                                         "created_at": "2026-11-01T10:02:00"})
        q = await server._refresh_quote_totals("Q1", ADMIN)
        assert q["grand_total"] == 500000 and q["discount"] == pytest.approx(out["discount"] + 10000)

        ws = await workspace("Q1", user=ADMIN)
        assert ws["totals"]["deal_price"] == 500000 and ws["totals"]["deal_met"]
        rows = quote_pdf.totals_rows(ws["quote"], ws["totals"], ws["preset"])
        labels = [r[0] for r in rows]
        assert "Less : Special Discount (deal price)" in labels   # also for Furniture's "After Discount" style
        sub = rows[0][1]
        assert sub + rows[1][1] == pytest.approx(ws["totals"]["value"])

        # Back to an ordinary discount: the deal price is cleared.
        back = await save_total("Q1", {"discount": 1000, "discount_pct": 0, "transport": 0}, user=ADMIN)
        assert back["deal_price"] == 0 and back["discount"] == 1000
    asyncio.run(go())


def test_excl_gst_deal_on_a_gst_extra_division():
    async def go():
        await _seed(server.db, division="MAP")
        out = await save_total("Q1", {"deal_price": 450000, "deal_price_basis": "excl"}, user=ADMIN)
        assert out["deal_price_basis"] == "excl"
        ws = await workspace("Q1", user=ADMIN)
        assert ws["totals"]["before_tax"] == 450000
    asyncio.run(go())


def test_a_deal_above_the_quotation_or_negative_is_refused():
    async def go():
        await _seed(server.db)
        with pytest.raises(HTTPException) as e:
            await save_total("Q1", {"deal_price": 900000}, user=ADMIN)
        assert e.value.status_code == 400 and "only lower" in e.value.detail
        with pytest.raises(HTTPException) as e:
            await save_total("Q1", {"deal_price": -5}, user=ADMIN)
        assert e.value.status_code == 400
        assert not (await server.db.quotes.find_one({"id": "Q1"})).get("deal_price")
    asyncio.run(go())


def test_approval_stands_while_the_deal_is_unchanged():
    async def go():
        await _seed(server.db)
        await save_total("Q1", {"deal_price": 500000}, user=ADMIN)
        await server.db.quotes.update_one({"id": "Q1"}, {"$set": {"approval": "approved"}})
        same = await save_total("Q1", {"deal_price": 500000, "deal_price_basis": "incl"}, user=ADMIN)
        assert same["approval"] == "approved"
        lower = await save_total("Q1", {"deal_price": 490000}, user=ADMIN)
        assert lower["approval"] == "pending"
    asyncio.run(go())


def test_another_company_cannot_set_a_deal_price():
    async def go():
        await _seed(server.db)
        with pytest.raises(HTTPException) as e:
            await save_total("Q1", {"deal_price": 500000}, user=OUTSIDER)
        assert e.value.status_code == 404
        assert not (await server.db.quotes.find_one({"id": "Q1"})).get("deal_price")
    asyncio.run(go())


def test_quotes_without_a_deal_price_print_as_before():
    t = lc.quote_total(100000, 5000, 18)
    assert "deal_price" not in t
    rows = quote_pdf.totals_rows({"tax_pct": 18}, t, {})
    assert rows[1][0] == "Less : Discount"
