"""Website enquiries into leads (docs/WEB_ENQUIRIES.md): pure rules. Synthetic data only."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import web_enquiry as webq  # noqa: E402

DIVS = [{"slug": "Furniture", "name": "Furniture"}, {"slug": "D&W", "name": "Doors & Windows"},
        {"slug": "MAP", "name": "Madio Architectural Plasters"}]


def test_phone_cleaning():
    assert webq.clean_phone("+91 98765-43210") == "9876543210"
    assert webq.clean_phone("09876543210") == "9876543210"
    assert webq.clean_phone("12345") == ""
    assert webq.clean_phone("5876543210") == ""


def test_parse_form_and_json():
    assert webq.parse_body(b"name=ZZ+Test&phone=9876543210", "application/x-www-form-urlencoded") == {
        "name": "ZZ Test", "phone": "9876543210"}
    assert webq.parse_body(b'{"name": "ZZ"}', "application/json") == {"name": "ZZ"}
    assert webq.parse_body(b"not json", "application/json") == {}


def test_clean_needs_name_and_mobile_and_keeps_extras():
    with pytest.raises(webq.WebEnquiryError):
        webq.clean({"name": "ZZ", "phone": "123"})
    with pytest.raises(webq.WebEnquiryError):
        webq.clean({"phone": "9876543210"})
    f = webq.clean({"name": " ZZ Rao ", "phone": "9876543210", "email": "bad", "interestedIn": "Doors & Windows",
                    "projectLocation": "Kokapet", "utm_source": "google", "message": "Need 12 windows"})
    assert f["name"] == "ZZ Rao" and f["email"] == "" and f["tracking"] == {"utm_source": "google"}
    note = webq.note_text(f)
    assert "projectLocation: Kokapet" in note and "Need 12 windows" in note and "utm_source=google" in note


def test_division_and_bot():
    assert webq.division_for("Doors & Windows", DIVS) == "D&W"
    assert webq.division_for("Wall plaster finish", DIVS) == "MAP"
    assert webq.division_for("Sofa set", DIVS) == "Furniture"
    assert webq.division_for("General", DIVS, "Furniture") == "Furniture"
    assert webq.is_bot({"website": "http://spam"}) and not webq.is_bot({"name": "x"})


def test_settings_and_rate_limit():
    s = webq.clean_settings({"enabled": True})
    assert s["enabled"] and len(s["token"]) >= 24
    assert webq.clean_settings({}, s)["token"] == s["token"]
    assert webq.clean_settings({"new_key": True}, s)["token"] != s["token"]
    rl = webq.RateLimit(limit=2, window=60)
    assert rl.allow("ip", 0) and rl.allow("ip", 1) and not rl.allow("ip", 2) and rl.allow("ip", 100)
