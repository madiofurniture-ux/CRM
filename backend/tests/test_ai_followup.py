"""AI-written follow-ups (ai_followup.py, docs/AI_FOLLOW_UPS.md): a draft for the salesperson, never sent, never told
landing prices, cash or private notes. Synthetic data only (ZZ names, 90000000xx phones); no real AI call is made."""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ai_followup as af  # noqa: E402
import po_reader  # noqa: E402
import server  # noqa: E402
from tenancy import stamp  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "ZZ Anu", "role": "admin"}
TODAY = date(2026, 12, 16)


def run(c):
    return asyncio.run(c)


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["ai_followup_test"])
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    yield


def _lead_ctx(**rec):
    record = {"name": "ZZ Priya", "stage": "Contacted", "requirement": "3 seater sofa", "created_at": "2026-12-01", **rec}
    values = {"first_name": "ZZ Priya", "staff": "ZZ Anu", "company": "ZZ Acme Furniture", "division": "Furniture"}
    return af.context("lead", record, values, TODAY)


def _quote_ctx(share=None, **rec):
    record = {"customer": "ZZ Ravi", "stage": "Quoted", "version": 1, "created_at": "2026-12-01", **rec}
    values = {"first_name": "ZZ Ravi", "staff": "ZZ Anu", "company": "ZZ Acme Furniture", "division": "Furniture",
              "quote_no": "AF-2612-9", "amount": "1,25,000", "valid_until": "18 Dec 2026",
              "link": "https://crm.example.test/q/qt_abc"}
    return af.context("quote", record, values, TODAY, share)


# ── what the AI may see ─────────────────────────────────────────────────────
def test_private_notes_never_reach_the_ai_and_amounts_are_taken_out():
    ctx = _lead_ctx(log=[
        {"at": "2026-12-10T10:00:00", "kind": "note", "text": "Landing price 42000, can go to 60k cash"},
        {"at": "2026-12-11T10:00:00", "kind": "call", "text": "Liked the grey fabric, budget 80000"},
        {"at": "2026-12-12T10:00:00", "kind": "note", "text": "Offer 10% discount if pushed"},
        {"at": "2026-12-13T10:00:00", "kind": "stage", "text": "Stage moved"},
    ])
    text = str(ctx)
    for word in ("42000", "60k", "cash", "Landing", "discount", "80000"):
        assert word not in text
    assert ctx["recent_notes"] == [{"on": "2026-12-11", "note": "Liked the grey fabric, budget [amount]"}]
    assert ctx["days_since_last_contact"] == 3


def test_the_situation_is_read_from_the_record():
    assert af.situation(_lead_ctx(stage="New")) == "new-lead"
    assert af.situation(_lead_ctx(log=[{"at": "2026-12-02", "kind": "note", "text": "called"}])) == "gone-quiet"
    assert af.situation(_quote_ctx({"views": 2, "last_viewed_at": "2026-12-15T09:00:00",
                                    "created_at": "2026-12-10"})) == "quote-opened"
    assert af.situation(_quote_ctx({"views": 0, "created_at": "2026-12-10"})) == "quote-expiring"
    ctx = _quote_ctx({"views": 0, "created_at": "2026-12-10"})
    ctx["days_to_expiry"] = 10
    assert af.situation(ctx) == "quote-not-opened"
    ctx["days_to_expiry"] = -1
    assert af.situation(ctx) == "quote-expired"


def test_ready_made_messages_fit_the_situation_and_are_signed():
    text = af.by_rules(_quote_ctx({"views": 1, "last_viewed_at": "2026-12-16", "created_at": "2026-12-10"}))
    assert text.startswith("Hi ZZ Ravi, this is ZZ Anu from ZZ Acme Furniture.")
    assert "had a look at quotation AF-2612-9" in text and text.endswith("– ZZ Anu, ZZ Acme Furniture")
    visit = af.by_rules(_lead_ctx(), "site-visit")
    assert "site" in visit and "3 seater sofa" in visit


# ── checking an AI draft ────────────────────────────────────────────────────
def test_an_ai_draft_with_another_amount_or_a_private_word_is_refused():
    ctx = _quote_ctx()
    ok = "Hi ZZ Ravi, your quotation AF-2612-9 for ₹1,25,000 is valid until 18 Dec 2026.\nhttps://crm.example.test/q/qt_abc"
    assert af.check_ai_text(ok, ctx) == ok
    assert af.check_ai_text("Hi ZZ Ravi, we can do it for ₹1,10,000 if you confirm today.", ctx) == ""
    assert af.check_ai_text("Hi ZZ Ravi, a 5000 rupees off is possible.", ctx) == ""
    assert af.check_ai_text("Hi ZZ Ravi, our margin is thin but we can help.", ctx) == ""
    assert af.check_ai_text("Hi ZZ Ravi, pay the balance in cash.", ctx) == ""


def test_draft_falls_back_to_rules_when_ai_is_off_fails_or_misbehaves():
    ctx = _lead_ctx(stage="New")
    off = run(af.draft(ctx))
    assert off["method"] == "rules" and "Thank you for your enquiry" in off["text"] and "off" in off["ai_note"]

    async def boom(*_a):
        raise po_reader.ReadError("The AI key on the server was not accepted.")
    failed = run(af.draft(ctx, use_ai=True, writer=boom))
    assert failed["method"] == "rules" and "not accepted" in failed["ai_note"]

    async def pricey(*_a):
        return {"message": "Hi ZZ Priya, special price ₹45,000 today only!", "why": "x"}
    refused = run(af.draft(ctx, use_ai=True, writer=pricey))
    assert refused["method"] == "rules" and "shouldn't" in refused["ai_note"]

    seen = {}

    async def good(c, purpose, tone, language):
        seen.update(purpose=purpose, tone=tone, language=language)
        return {"message": "नमस्ते ZZ Priya, आपकी सोफ़े की ज़रूरत के बारे में कब बात कर सकते हैं?\n– ZZ Anu, ZZ Acme Furniture",
                "why": "New enquiry, first contact."}
    ai = run(af.draft(ctx, "follow-up", "short", "hi", use_ai=True, writer=good))
    assert ai["method"] == "ai" and ai["why"] == "New enquiry, first contact."
    assert seen == {"purpose": "follow-up", "tone": "short", "language": "hi"}
    assert run(af.draft(ctx, "bogus", "loud", "fr", use_ai=True, writer=good))["method"] == "ai"


def test_the_prompt_carries_no_private_fields():
    ctx = _lead_ctx(log=[{"at": "2026-12-11", "kind": "note", "text": "cost 30000 margin 40%"}])
    p = af.prompt(ctx, "auto", "friendly", "te")
    assert "30000" not in p and "margin 40" not in p and "Telugu" in p


# ── the route ───────────────────────────────────────────────────────────────
async def _lead():
    doc = stamp({"id": "l1", "name": "ZZ Priya", "phone": "9000000022", "stage": "New", "division": "Furniture",
                 "assigned_to": ADMIN["name"], "created_at": "2026-12-01T00:00:00",
                 "log": [{"at": "2026-12-02T00:00:00", "kind": "note", "text": "cash deal, landing 30000"}]}, "leads", ADMIN)
    await server.db.leads.insert_one(dict(doc))


def test_the_route_drafts_for_a_lead_and_sends_nothing(monkeypatch):
    run(_lead())
    body = server.WhatsAppAiDraft(record_type="lead", record_id="l1")
    out = run(server.whatsapp_ai_draft(body, ADMIN))
    assert out["method"] == "rules" and out["text"].startswith("Hi ZZ,")
    assert out["situation"] == "gone-quiet"          # a private note still counts as contact
    assert run(server.db.notification_logs.count_documents({})) == 0

    captured = {}

    async def fake(ctx, purpose, tone, language):
        captured["ctx"] = ctx
        return {"message": "Hi ZZ Priya, when can we talk about your sofa?\n– ZZ Anu", "why": "Gone quiet."}
    monkeypatch.setattr(af, "write_with_claude", fake)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    out = run(server.whatsapp_ai_draft(body, ADMIN))
    assert out["method"] == "ai" and "sofa" in out["text"]
    assert "30000" not in str(captured["ctx"]) and "cash" not in str(captured["ctx"])
    assert run(server.whatsapp_ai_status(ADMIN))["ai_on"] is True


def test_another_company_cannot_draft_on_a_record():
    run(_lead())
    other = {"id": "u9", "tenant_id": "globex", "name": "ZZ Other", "role": "admin"}
    with pytest.raises(Exception):
        run(server.whatsapp_ai_draft(server.WhatsAppAiDraft(record_type="lead", record_id="l1"), other))

def test_hindi_telugu_and_hinglish_private_notes_and_spelt_out_amounts_stay_out():
    for note in ("लैंडिंग पचास हजार, नकद स्वीकार", "ల్యాండింగ్ ధర చెప్పాను", "నగదు ఇస్తారు",
                 "nakad dega", "budget teen lakh", "पचास हज़ार रुपये", "యాభై వేలు"):
        assert af.safe_note(note) == "", note
    assert af.safe_note("ग्राहक अगले हफ्ते शोरूम आएंगे") == "ग्राहक अगले हफ्ते शोरूम आएंगे"
    assert af.safe_note("వచ్చే వారం షోరూమ్‌కి వస్తారు") == "వచ్చే వారం షోరూమ్‌కి వస్తారు"


def test_an_ai_draft_with_an_amount_in_words_or_a_private_word_in_hindi_or_telugu_is_refused():
    ctx = {"record_type": "lead", "amount": "", "link": ""}
    assert af.check_ai_text("नमस्ते, आपका सोफ़ा ₹पचास हज़ार में मिलेगा।", ctx) == ""
    assert af.check_ai_text("నమస్తే, సోఫా యాభై వేలకు వస్తుంది.", ctx) == ""
    assert af.check_ai_text("नमस्ते, नकद देने पर छूट मिलेगी।", ctx) == ""
    assert af.check_ai_text("Hi, it comes to fifty thousand.", ctx) == ""
    ok = "नमस्ते, क्या आप इस हफ्ते शोरूम आ सकते हैं?"
    assert af.check_ai_text(ok, ctx) == ok
