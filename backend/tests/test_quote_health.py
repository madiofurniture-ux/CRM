"""Deal health, readiness and next step for one quotation (quote_health.py)."""
from datetime import date

import quote_health as h

TODAY = date(2026, 12, 17)


def test_good_when_in_touch_recently():
    r = h.health({"date": "2026-12-15"}, today=TODAY, last_touch=date(2026, 12, 16), last_what="Call")
    assert r["level"] == "Good" and r["days_quiet"] == 1 and r["last_what"] == "Call"


def test_fair_when_quiet_a_week_or_revised_often():
    r = h.health({"date": "2026-12-01", "version": 4}, today=TODAY, last_touch=date(2026, 12, 8))
    assert r["level"] == "Fair"
    assert r["reasons"] == ["No contact for 9 days", "Revised 3 times"]


def test_poor_when_expired_or_quiet_two_weeks():
    assert h.health({"date": "2026-12-01", "valid_until": "2026-12-10"}, today=TODAY,
                    last_touch=date(2026, 12, 16))["level"] == "Poor"
    r = h.health({"date": "2026-11-20"}, today=TODAY, last_touch=None)
    assert r["level"] == "Poor" and r["days_quiet"] == 27


def test_readiness_asks_gstin_only_of_business_buyers():
    person = h.readiness({"customer_id": "c1"}, {"address": "Kondapur"}, today=TODAY)
    assert {i["id"]: i["done"] for i in person} == {"customer": True, "gstin": True, "address": True,
                                                    "approval": True, "valid": True}
    firm = h.readiness({"customer_id": "c1", "approval": "pending"}, {"company": "Acme", "address": ""},
                       today=TODAY, lead={"location": "Gachibowli"})
    done = {i["id"]: i["done"] for i in firm}
    assert done["gstin"] is False and done["approval"] is False and done["address"] is True


def test_next_step_follows_what_is_missing():
    items = h.readiness({"customer_id": "c1", "gstin": "36AAAAA0000A1Z5"}, {"company": "Acme", "address": "x"}, today=TODAY)
    assert "Ask for the order" in h.next_step("Negotiation", {"days_quiet": 1}, items, converted=False)["text"]
    items[3]["done"] = False
    assert h.next_step("Negotiation", {"days_quiet": 1}, items, converted=False)["text"] == \
        "Before the order: get the discount approved."
    assert "Call the customer today" in h.next_step("Quoted", {"days_quiet": 8}, items, converted=False)["text"]
    assert h.next_step("Quoted", {"days_quiet": 0}, items, converted=True)["text"].startswith("Won")
    assert h.next_step("Lost", {"days_quiet": 0}, items, converted=False) == {"text": "", "tip": ""}
