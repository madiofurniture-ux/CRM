"""forecast.py: deals by close month in Won / Commit / Best case / Pipeline against monthly targets."""
from datetime import date

import forecast as f

TODAY = date(2026, 12, 18)
STAGE = {"New": 10, "Qualified": 30, "Quoted": 50, "Negotiation": 70}


def chance(d):
    return d["probability"] if isinstance(d.get("probability"), (int, float)) else STAGE.get(d.get("stage"), 0)


def deal(i, status="Open", stage="Quoted", value=100000, close="2026-12-28", closed="", **kw):
    return {"id": f"d{i}", "name": f"Deal {i}", "status": status, "stage": stage, "value": value,
            "expected_close": close, "closed_at": closed, "division_key": kw.pop("div", "furniture"), **kw}


def test_months_and_categories():
    out = f.build([
        deal(1, stage="Negotiation", value=200000),                      # commit, Dec
        deal(2, stage="Quoted", value=100000),                           # best case, Dec
        deal(3, stage="New", value=50000, close="2027-01-10"),           # pipeline, Jan
        deal(4, status="Won", stage="Won", value=300000, closed="2026-12-05"),
        deal(5, status="Lost", value=999999, closed="2026-12-06"),       # ignored
        deal(6, stage="Quoted", value=80000, probability=90),            # own confidence wins: commit
    ], chance, TODAY, months=3)
    dec, jan, feb = out["months"]
    assert [m["month"] for m in out["months"]] == ["2026-12", "2027-01", "2027-02"]
    assert dec["won"] == 300000 and dec["won_count"] == 1
    assert dec["commit"] == 280000 and dec["best_case"] == 100000 and dec["pipeline"] == 0
    assert dec["weighted"] == 300000 + 140000 + 50000 + 72000
    assert jan["pipeline"] == 50000 and jan["weighted"] == 5000
    assert feb["weighted"] == 0 and dec["target"] is None and dec["gap"] is None


def test_passed_and_missing_close_dates_are_listed_apart():
    out = f.build([deal(1, close="2026-11-30", value=40000), deal(2, close="", value=60000)], chance, TODAY)
    assert sum(m["weighted"] for m in out["months"]) == 0
    assert [a["reason"] for a in out["attention"]] == ["No close date", "Close date passed"]
    assert out["attention_value"] == 100000


def test_targets_company_division_and_hidden():
    targets = f.clean_targets({"2026-12": {"_all": "1000000", "furniture": 600000, "map": -5},
                               "bad": {"_all": 1}, "2027-13": {"_all": 1}})
    assert targets == {"2026-12": {"_all": 1000000, "furniture": 600000}}
    out = f.build([deal(1, status="Won", stage="Won", value=250000, closed="2026-12-01")], chance, TODAY, 1, targets)
    assert out["months"][0]["target"] == 1000000 and out["months"][0]["gap"] == 750000
    assert out["months"][0]["attained_pct"] == 25
    by_div = f.build([], chance, TODAY, 1, targets, division="furniture")
    assert by_div["months"][0]["target"] == 600000
    hidden = f.build([], chance, TODAY, 1, targets, show_targets=False)
    assert hidden["months"][0]["target"] is None and hidden["totals"]["target"] is None


def test_split_targets_add_up_and_months_wrap():
    assert f.target_for({"2027-01": {"furniture": 5, "map": 7}}, "2027-01") == 12
    assert f.months_from(date(2026, 11, 3), 3) == ["2026-11", "2026-12", "2027-01"]
    assert len(f.months_from(TODAY, 99)) == f.MAX_MONTHS
