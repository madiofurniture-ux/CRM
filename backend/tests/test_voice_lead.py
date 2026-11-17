"""Speak a lead: text said aloud becomes a draft lead to check; nothing is saved (docs/LEAD_ASSISTANT.md)."""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import po_reader  # noqa: E402
import server  # noqa: E402
import voice_lead as vl  # noqa: E402

TODAY = date(2026, 11, 16)                    # a Monday
SOURCES = ["Walk-in", "Instagram", "Referral", "Architect"]


@pytest.mark.parametrize("said,phone", [
    ("call him on 9848012345", "9848012345"),
    ("phone 98480 12345 please", "9848012345"),
    ("number is 98480-12345", "9848012345"),
    ("mobile +91 98480 12345", "9848012345"),
    ("nine eight four eight zero one two three four five", "9848012345"),
    ("nine eight four eight double zero one two three four", "9848001234"),
    ("his number 1234567890", ""),                    # not a mobile (starts with 1)
    ("order 12 chairs", ""),
])
def test_a_phone_is_found_however_it_was_said(said, phone):
    assert vl.find_phone(said) == phone


def test_name_budget_division_source_and_follow_up_from_plain_words():
    said = ("Customer name is Ramesh Kumar, phone 98480 12345, wants a 3 seater sofa and a dining table, budget 5 lakh, "
            "came through Instagram, call him tomorrow.")
    d = vl.clean(vl.by_rules(said, TODAY, SOURCES), TODAY, SOURCES)
    assert (d["name"], d["phone"], d["division"], d["source"], d["value"], d["follow_up_date"]) == (
        "Ramesh Kumar", "9848012345", "Furniture", "Instagram", 500000, "2026-11-17")
    assert "sofa" in d["requirement"] and d["reference"] == "Instagram"
    assert vl.missing(d) == []


@pytest.mark.parametrize("said,value", [("budget 2.5 lakhs", 250000), ("around 50 thousand", 50000), ("1 crore villa", 10000000),
                                        ("budget 450000", 450000), ("50k only", 50000), ("no money talk", 0)])
def test_a_budget_in_rupees(said, value):
    assert vl.find_value(said) == value


@pytest.mark.parametrize("said,when", [("tomorrow", "2026-11-17"), ("day after tomorrow", "2026-11-18"), ("in 3 days", "2026-11-19"),
                                       ("in 2 weeks", "2026-11-30"), ("next week", "2026-11-23"), ("on Friday", "2026-11-20"),
                                       ("on monday", "2026-11-23"), ("on 20th November", "2026-11-20"), ("on 5 jan", "2027-01-05"),
                                       ("whenever", "")])
def test_a_follow_up_date_from_today(said, when):
    assert vl.find_followup(said, TODAY) == when


def test_division_by_what_they_want_and_a_referrer():
    assert vl.find_division("two UPVC windows and a sliding door") == "D&W"
    assert vl.find_division("texture paint for the living room walls") == "MAP"
    assert vl.find_division("hello") == ""
    assert vl.find_source("referred by Suresh Reddy, wants a bed", SOURCES) == ("Referral", "Suresh Reddy")
    assert vl.find_source("saw us on tiktok", SOURCES) == ("", "")
    assert vl.find_source("facebook ad", SOURCES) == ("", "")          # a channel the company does not list is not guessed


def test_whatever_claude_says_is_checked_before_it_is_shown():
    raw = {"name": "  Anita   Rao ", "phone": "+91 98765 43210", "division": "Electronics", "source": "instagram",
           "reference": "x" * 200, "budget_rupees": "300000", "follow_up_date": "2026-11-20", "requirement": "a bed", "location": "Miyapur"}
    d = vl.clean(raw, TODAY, SOURCES)
    assert (d["name"], d["phone"], d["division"], d["source"], d["value"], d["follow_up_date"]) == (
        "Anita Rao", "9876543210", "", "Instagram", 300000, "2026-11-20")      # an unknown division is dropped; a source is spelt as ours
    assert len(d["reference"]) == 80 and d["location"] == "Miyapur"
    bad = vl.clean({"name": "123", "phone": "12345", "budget_rupees": -5, "follow_up_date": "2020-01-01"}, TODAY, SOURCES)
    assert (bad["name"], bad["phone"], bad["value"], bad["follow_up_date"]) == ("", "", 0, "")     # past dates and nonsense are not offered
    assert vl.clean({"follow_up_date": "2099-01-01"}, TODAY)["follow_up_date"] == ""
    assert vl.clean(None, TODAY)["name"] == ""


def test_claude_leads_and_the_rules_fill_what_it_left_empty(monkeypatch):
    async def fake(text, today, sources, language):
        return {"name": "Ramesh Kumar", "phone": "", "requirement": "3 seater sofa", "division": "Furniture", "source": "",
                "reference": "", "budget_rupees": 0, "follow_up_date": "", "location": "Kondapur", "notes": ""}
    monkeypatch.setattr(vl, "read_with_claude", fake)
    out = asyncio.run(vl.draft("name is Ramesh Kumar phone 98480 12345 instagram", TODAY, SOURCES, "en-IN", use_ai=True))
    d = out["draft"]
    assert out["method"] == "ai" and (d["name"], d["requirement"], d["location"]) == ("Ramesh Kumar", "3 seater sofa", "Kondapur")
    assert (d["phone"], d["source"]) == ("9848012345", "Instagram")                  # from the rules
    assert out["missing"] == []


def test_when_claude_is_off_or_fails_the_rules_still_answer(monkeypatch):
    async def boom(*a, **k):
        raise po_reader.ReadError("The reader is not reachable right now.")
    monkeypatch.setattr(vl, "read_with_claude", boom)
    out = asyncio.run(vl.draft("Customer Meena phone 9848012345", TODAY, SOURCES, "", use_ai=True))
    assert out["method"] == "rules" and "not reachable" in out["ai_note"] and out["draft"]["phone"] == "9848012345"
    off = asyncio.run(vl.draft("Customer Meena", TODAY, SOURCES, "", use_ai=False))
    assert off["method"] == "rules" and off["missing"] == ["phone", "source", "reference"]
    assert asyncio.run(vl.draft("   ", TODAY, SOURCES, "", use_ai=True))["method"] == "rules"        # nothing said: nothing sent anywhere


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["voice_lead"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    T = server.DEFAULT_TENANT
    asyncio.run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
        {"id": "v1", "tenant_id": T, "username": "viewer", "name": "Viewer", "role": "user", "role_id": "r-view"}]))
    asyncio.run(db.roles.insert_one({"id": "r-view", "tenant_id": T, "name": "View", "permissions": [
        {"module": "leads", "view": True, "create": False, "edit": False, "delete": False, "approve": False, "export": False, "scope": "all"}]}))
    return TestClient(server.app), db


H = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
VIEWER = {"Authorization": "Bearer " + auth.create_token("v1", "viewer", "user")}


def test_the_route_reads_a_note_saves_nothing_and_needs_the_create_grant(api):
    c, db = api
    r = c.post("/api/voice/lead-draft", headers=H, json={"text": "Customer Ravi Teja phone 9848012345 wants a bed, referral", "language": "te-IN"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["method"] == "rules" and body["draft"]["name"] == "Ravi Teja" and body["draft"]["phone"] == "9848012345"
    assert body["draft"]["source"] in ("Referral", "") and "transcript" in body
    assert asyncio.run(db.leads.count_documents({})) == 0                                  # a draft, not a lead
    assert c.post("/api/voice/lead-draft", headers=VIEWER, json={"text": "hello"}).status_code == 403
    assert c.post("/api/voice/lead-draft", headers=H, json={"text": ""}).status_code == 422
    assert c.get("/api/voice/status", headers=H).json() == {"ai": False}


@pytest.mark.parametrize("said,want", [
    ("Customer Anita Rao phone 9848012345 wants a three seater sofa budget 4 lakh referred by Suresh", "a three seater sofa"),
    ("He is looking for two UPVC windows, call him tomorrow.", "two UPVC windows"),
    ("Needs texture paint for the living room. Budget 50 thousand", "texture paint for the living room"),
    ("Interested in a king size bed", "a king size bed"),
    ("Just visited the showroom today. Will think.", ""),                      # no wish stated: nothing is guessed
    ("nine eight seven six five zero one two three four", ""),
])
def test_the_requirement_is_what_they_want_not_the_whole_note(said, want):
    assert vl.find_requirement(said) == want
