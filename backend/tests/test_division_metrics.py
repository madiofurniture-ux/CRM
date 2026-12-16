from datetime import date

import business_pulse as pulse

TODAY = date(2026, 12, 16)   # a Wednesday; week starts Mon 14 Dec


def test_periods_and_division_split():
    visitors = [{"date": "2026-12-15", "divisions": ["Furniture", "MAP"]}, {"date": "2026-11-20", "division": "D&W"}]
    leads = [{"date": "2026-12-14", "division": "Furniture"}, {"date": "2026-12-09", "division": "MAP"}]
    quotes = [{"date": "2026-12-15", "division": "Furniture", "grand_total": 118000, "tax_total": 18000},
              {"date": "2026-11-02", "division": "D&W", "before_tax": 50000, "grand_total": 59000},
              {"date": "2026-04-01", "division": "MAP", "value": 20000}]
    sales = [{"date": "2026-12-16", "division": "Furniture", "value": 236000, "tax_total": 36000, "status": "Confirmed"},
             {"date": "2026-12-01", "division": "MAP", "value": 10000, "status": "Cancelled"},
             {"date": "2026-03-31", "division": "MAP", "value": 99999}]
    out = pulse.division_metrics(sales, quotes, leads, visitors, today=TODAY)
    keys = [p["key"] for p in out["periods"]]
    assert keys == ["week", "last_week", "month", "last_month", "fy"]
    wk = out["table"]["week"]
    assert wk["Furniture"]["walkins"] == 1 and wk["MAP"]["walkins"] == 1 and wk["Total"]["walkins"] == 1
    assert wk["Furniture"]["quotes"] == 1 and wk["Furniture"]["quote_value"] == 100000
    assert wk["Furniture"]["sales"] == 1 and wk["Furniture"]["sale_value"] == 200000
    assert out["table"]["last_week"]["MAP"]["leads"] == 1
    lm = out["table"]["last_month"]
    assert lm["D&W"]["quote_value"] == 50000 and lm["D&W"]["walkins"] == 1
    fy = out["table"]["fy"]
    assert fy["Total"]["quotes"] == 3 and fy["Total"]["sales"] == 1          # cancelled and last-FY sale left out
    assert fy["MAP"]["quote_value"] == 20000
    assert out["monthly"][0]["month"] == "2026-04" and out["monthly"][-1]["month"] == "2026-12"
    assert out["monthly"][-1]["Total"]["sale_value"] == 200000
    assert "Other" not in out["divisions"]
