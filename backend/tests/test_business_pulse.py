"""Sales & collections pulse (business_pulse.py): figures worked by hand, cash left out without view_cash."""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import business_pulse as bp  # noqa: E402

TODAY = date(2026, 12, 16)
SALES = [
    {"id": "s1", "sale_no": "SO-1", "date": "2026-12-05", "value": 1000, "paid": 400, "balance": 600, "customer": "A", "division": "Furniture"},
    {"id": "s2", "sale_no": "SO-2", "date": "2026-11-10", "value": 500, "paid": 500, "balance": 0, "customer": "B", "division": "MAP"},
    {"id": "s3", "sale_no": "SO-3", "date": "2026-08-01", "value": 800, "paid": 0, "balance": 800, "customer": "A", "division": "D&W"},
    {"id": "s4", "date": "2026-12-01", "value": 9999, "balance": 9999, "status": "Cancelled", "division": "MAP"},
]
PAYMENTS = [
    {"id": "p1", "date": "2026-12-06", "amount": 300, "mode": "Bank", "division": "Furniture", "customer": "A"},
    {"id": "p2", "date": "2026-12-07", "amount": 100, "mode": "Other", "division": "Furniture", "customer": "A"},
    {"id": "p3", "date": "2026-11-12", "amount": 500, "mode": "UPI", "division": "MAP", "customer": "B"},
    {"id": "p4", "date": "2026-12-08", "amount": 50, "mode": "Bank", "direction": "Refund", "division": "MAP"},
]
QUOTES = [{"date": "2026-12-01", "status": "Sent", "grand_total": 2000, "division": "Furniture"},
          {"date": "2026-11-01", "status": "Won", "grand_total": 1000, "division": "Furniture"},
          {"date": "2026-10-01", "status": "Sent", "grand_total": 700, "valid_until": "2026-11-01", "division": "MAP"}]
LEADS = [{"date": "2026-10-01"}, {"date": "2026-12-02"}, {"date": "2025-12-02"}]
VISITORS = [{"date": "2026-10-01"}, {"date": "2026-10-02"}, {"date": "2026-10-03", "visit_kind": "architect"}]


def k(out):
    return {x["key"]: x["value"] for x in out["kpis"]}


def test_pulse_with_cash():
    out = bp.build(SALES, PAYMENTS, QUOTES, LEADS, VISITORS, today=TODAY)
    v = k(out)
    assert v["booked_mtd"] == 1000            # s4 is cancelled
    assert v["collected_mtd"] == 350          # 300 + 100 cash − 50 refund
    assert v["receivables"] == 1400
    assert v["pipeline"] == 2000              # the expired and the won quotation are out
    assert v["booked_fy"] == 2300
    assert v["collection_rate"] == round(850 / 2300 * 100)
    assert out["cash_hidden"] is False
    dec = out["trend"][-1]
    assert dec["month"] == "2026-12" and dec["booked"] == 1000 and dec["Furniture"] == 1000 and dec["collected"] == 350
    assert len(out["trend"]) == 12
    ages = {a["name"]: a["value"] for a in out["ageing"]}
    assert ages["0–30 days"] == 600 and ages["Over 90 days"] == 800
    assert out["top_owing"][0]["balance"] == 800 and out["top_owing"][0]["order_no"] == "SO-3"
    funnel = {f["name"]: f["value"] for f in out["funnel"]}
    assert funnel == {"Walk-ins": 2, "Leads": 2, "Quotations": 3, "Orders": 3, "Fully paid": 1}
    assert {m["name"] for m in out["by_mode"]} == {"Bank", "Other", "UPI"}


def test_pulse_hides_cash_without_view_cash():
    out = bp.build(SALES, PAYMENTS, QUOTES, LEADS, VISITORS, today=TODAY, show_cash=False)
    assert out["cash_hidden"] is True
    assert k(out)["collected_mtd"] == 250
    assert "Other" not in {m["name"] for m in out["by_mode"]}
    assert all(r["mode"] != "Other" for r in out["recent_receipts"])


def test_pulse_by_division():
    out = bp.build(SALES, PAYMENTS, QUOTES, LEADS, VISITORS, today=TODAY, division="MAP")
    v = k(out)
    assert v["booked_mtd"] == 0 and v["receivables"] == 0 and v["booked_fy"] == 500
    names = [d["name"] for d in out["divisions"]]
    assert names[:3] == ["Furniture", "MAP", "D&W"]
