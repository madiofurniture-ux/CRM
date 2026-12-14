"""The new-lead response clock, pure (lead_response.py, docs/LEAD_RESPONSE.md)."""
from datetime import datetime

import pytest

import lead_response as lr

IST = lr.IST
S = lr.clean_settings({})


def ist(y, mo, d, h, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=IST)


def test_due_two_working_hours_later_same_day():
    # Tuesday 15 Dec 2026, 11 am -> due at 1 pm.
    assert lr.add_working_hours(ist(2026, 12, 15, 11), 2, S) == ist(2026, 12, 15, 13)


def test_evening_lead_carries_to_next_working_morning():
    # 7:30 pm: half an hour today, an hour and a half tomorrow from 10 am -> 11:30 am.
    assert lr.add_working_hours(ist(2026, 12, 15, 19, 30), 2, S) == ist(2026, 12, 16, 11, 30)


def test_night_and_early_morning_leads_start_at_opening():
    assert lr.add_working_hours(ist(2026, 12, 15, 23), 2, S) == ist(2026, 12, 16, 12)
    assert lr.add_working_hours(ist(2026, 12, 16, 7), 2, S) == ist(2026, 12, 16, 12)


def test_sunday_and_holidays_are_skipped():
    # Saturday 7 pm: 1 hour Saturday, Sunday closed, the rest Monday morning.
    assert lr.add_working_hours(ist(2026, 12, 19, 19), 2, S) == ist(2026, 12, 21, 11)
    s = lr.clean_settings({"holidays": ["2026-12-21"]})
    assert lr.add_working_hours(ist(2026, 12, 19, 19), 2, s) == ist(2026, 12, 22, 11)


def test_utc_input_is_read_in_india_time():
    # 05:30 UTC is 11:00 IST.
    due = lr.add_working_hours("2026-12-15T05:30:00+00:00", 2, S)
    assert due == ist(2026, 12, 15, 13)
    assert lr.clock_for("2026-12-15T05:30:00+00:00", S) == {
        "response_due_at": "2026-12-15T07:30:00+00:00", "response_escalate_at": "2026-12-15T09:30:00+00:00"}


def test_settings_are_checked():
    with pytest.raises(lr.ResponseSettingsError):
        lr.clean_settings({"hours": 4, "escalate_hours": 2})
    with pytest.raises(lr.ResponseSettingsError):
        lr.clean_settings({"start": "20:00", "end": "10:00"})
    with pytest.raises(lr.ResponseSettingsError):
        lr.clean_settings({"days": []})
    with pytest.raises(lr.ResponseSettingsError):
        lr.clean_settings({"holidays": ["Christmas"]})
    s = lr.clean_settings({"hours": "1.5", "escalate_hours": 3, "start": "9:30", "days": [0, 1, 2, 3, 4]})
    assert (s["hours"], s["start"], s["days"]) == (1.5, "09:30", [0, 1, 2, 3, 4])


def test_states():
    lead = {"response_due_at": lr.to_iso(ist(2026, 12, 15, 13))}
    assert lr.state(lead, ist(2026, 12, 15, 11)) == "waiting"
    assert lr.state(lead, ist(2026, 12, 15, 12, 40)) == "due_soon"
    assert lr.state(lead, ist(2026, 12, 15, 13)) == "overdue"
    assert lr.state({**lead, "first_contacted_at": "x"}, ist(2026, 12, 15, 14)) == "contacted"
    assert lr.state({}, ist(2026, 12, 15, 14)) == ""


def test_first_contact_evidence():
    created = lr.to_iso(ist(2026, 12, 15, 11))
    lead = {"created_at": created, "stage": "New",
            "log": [{"at": created, "kind": "whatsapp", "text": "captured"},          # written as it was made
                    {"at": lr.to_iso(ist(2026, 12, 15, 11, 20)), "kind": "note"}],  # a note isn't contact
            "stage_history": [{"from": "", "to": "New", "at": created}]}
    first, closed = ["new"], ["won", "lost"]
    assert lr.first_contact(lead, first_stages=first, closed_stages=closed) == ""
    # A call before the lead was made doesn't count; one after does.
    calls = [{"created_at": lr.to_iso(ist(2026, 12, 15, 10))}, {"created_at": lr.to_iso(ist(2026, 12, 15, 12))}]
    assert lr.first_contact(lead, calls=calls) == lr.to_iso(ist(2026, 12, 15, 12))
    # An outbound message counts, an inbound one doesn't.
    msgs = [{"direction": "inbound", "created_at": lr.to_iso(ist(2026, 12, 15, 11, 5))},
            {"direction": "outbound", "created_at": lr.to_iso(ist(2026, 12, 15, 11, 30))}]
    assert lr.first_contact(lead, calls=calls, messages=msgs) == lr.to_iso(ist(2026, 12, 15, 11, 30))
    # A visit in the follow-up log, and a move to Contacted (not straight to Lost).
    later = {**lead, "log": lead["log"] + [{"at": lr.to_iso(ist(2026, 12, 15, 11, 10)), "kind": "visit"}]}
    assert lr.first_contact(later) == lr.to_iso(ist(2026, 12, 15, 11, 10))
    lost = {**lead, "stage_history": [{"to": "Lost", "at": lr.to_iso(ist(2026, 12, 15, 11, 15))}]}
    assert lr.first_contact(lost, first_stages=first, closed_stages=closed) == ""
    moved = {**lead, "stage_history": [{"to": "Contacted", "at": lr.to_iso(ist(2026, 12, 15, 11, 15))}]}
    assert lr.first_contact(moved, first_stages=first, closed_stages=closed) == lr.to_iso(ist(2026, 12, 15, 11, 15))


def test_due_actions_once_each():
    lead = {"stage": "New", "response_due_at": lr.to_iso(ist(2026, 12, 15, 13)),
            "response_escalate_at": lr.to_iso(ist(2026, 12, 15, 15))}
    assert lr.due_actions(lead, ist(2026, 12, 15, 12)) == []
    assert lr.due_actions(lead, ist(2026, 12, 15, 13)) == ["alert"]
    assert lr.due_actions({**lead, "response_alerted_at": "x"}, ist(2026, 12, 15, 14)) == []
    assert lr.due_actions(lead, ist(2026, 12, 15, 15)) == ["alert", "escalate"]
    assert lr.due_actions({**lead, "first_contacted_at": "x"}, ist(2026, 12, 15, 15)) == []
    assert lr.due_actions({**lead, "stage": "Lost"}, ist(2026, 12, 15, 15), ["won", "lost"]) == []


def test_a_tiny_working_window_still_gives_a_due_time():
    # One working minute a day: 72 working hours is 4,320 working days away, not "never".
    s = {**S, "start": "10:00", "end": "10:01"}
    due = lr.add_working_hours(ist(2026, 12, 15, 9), 72, s)
    assert due is not None and due > ist(2036, 1, 1, 0)
