"""Lead score (docs/LEAD_SCORE.md): bands, reasons and the next step, from rules only."""
from datetime import date

import lead_score as ls

TODAY = date(2026, 12, 16)
CLOSED = ["won", "Won", "lost", "Lost"]


def run(lead, **kw):
    return ls.score(lead, closed=CLOSED, today=TODAY, **kw)


def test_won_and_lost_leads_get_no_score():
    assert run({"stage": "Won"}) is None
    assert run({"stage": "lost"}) is None


def test_architect_lead_with_big_value_in_touch_is_hot():
    out = run({"stage": "Quoted", "source": "Architect", "architect_id": "a1", "architect_came": True,
               "value": 650000, "phone": "9876543210", "follow_up_date": "2026-12-18",
               "log": [{"at": "2026-12-15T10:00:00", "text": "called"}], "created_at": "2026-12-01T09:00:00"})
    assert out["band"] == "Hot" and out["value"] >= 65
    assert "Came through an architect" in out["reasons"]
    assert out["next_step"] == "Follow up on 18 Dec as planned"


def test_silent_lead_with_missed_follow_up_is_cold_and_says_call_now():
    out = run({"stage": "Contacted", "source": "Instagram", "phone": "9876543210",
               "follow_up_date": "2026-11-20", "created_at": "2026-10-01T09:00:00",
               "first_contacted_at": "2026-10-02T09:00:00"})
    assert out["band"] == "Cold"
    assert "No contact for 75 days" in out["reasons"]
    assert out["next_step"] == "Call now: the follow-up was due 20 Nov"


def test_brand_new_lead_nobody_called_says_call_today():
    out = run({"stage": "New", "source": "Walk-in", "phone": "9876543210", "created_at": "2026-12-16T08:00:00"})
    assert out["next_step"].startswith("Call today")


def test_a_lead_with_a_quotation_is_told_to_chase_it_not_to_send_one():
    lead = {"stage": "Qualified", "value": 200000, "phone": "1", "first_contacted_at": "2026-11-01",
            "log": [{"at": "2026-11-20"}], "follow_up_date": "2026-12-20", "created_at": "2026-11-01"}
    assert run(lead, has_quote=False)["next_step"] == "Send the quotation: the requirement and budget are known"
    # Not looked up (None) is not "no quotation": never ask for a second one on a guess.
    assert not run(lead)["next_step"].startswith("Send the quotation")
    assert run(lead, has_quote=True)["next_step"] == "Chase the quotation: no word for over a week"


def test_score_stays_between_0_and_100_and_reads_odd_dates():
    out = run({"stage": "Nonsense", "value": "abc", "confidence_level": "x", "created_at": "15-12-2026",
               "log": [{"at": None}, "not a dict"]})
    assert 0 <= out["value"] <= 100
    assert ls.last_touch({"created_at": "15-12-2026"}) == date(2026, 12, 15)


def test_company_stage_probabilities_are_used():
    lead = {"stage": "Site visit done", "phone": "1", "created_at": "2026-12-16", "follow_up_date": "2026-12-17"}
    low = run(lead)["value"]
    high = run(lead, stage_points={"Site visit done": 80})["value"]
    assert high - low == 35
