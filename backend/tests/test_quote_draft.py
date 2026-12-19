"""Quotation drafts from typed or spoken notes (quote_draft.py, docs/QUOTE_DRAFTS.md): the AI only writes lines and
is never shown a price, cost or cash; the CRM matches the lines to its own stock / finishes / typologies as the person
and prices them; nothing is saved until the rep presses Create, and then only through the screens' own saves. D&W
openings are priced from a vendor price list only for people who may use price lists. The AI is a scripted fake: no
key, no network. Synthetic data only."""
import asyncio
import json
from datetime import date
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

import auth as auth_mod
import po_reader
import quote_draft as qd
import server

T = "zzqd"
TODAY = date(2026, 12, 18)
ALL = {"view": True, "create": True, "edit": True, "delete": True, "approve": False, "export": False}


def run(c):
    return asyncio.run(c)


class FakeAI:
    def __init__(self, lines, **extra):
        self.data = {"lines": lines, **extra}
        self.beta = NS(messages=NS(create=self._create))
        self.kw = None

    async def _create(self, **kw):
        self.kw = kw
        return NS(stop_reason="tool_use",
                  content=[NS(type="tool_use", id="t1", name="make_draft", input=self.data)],
                  usage=NS(input_tokens=1500, output_tokens=300, cache_read_input_tokens=0,
                           cache_creation_input_tokens=0))


# ── pure parts ──────────────────────────────────────────────────────────────
def test_master_data_values_are_matched_and_strict_lists_refuse_guesses():
    assert qd.pick("marmarino", ["Lime Wash", "Marmarino"]) == "Marmarino"
    assert qd.pick("Marmorino", ["Lime Wash", "Marmarino"]) == "Marmarino"          # a spoken spelling
    assert qd.pick("Gold leaf", ["Lime Wash", "Marmarino"]) == ""
    ctx = {"division": "D&W", "typologies": [{"code": "T-01", "name": "2 Track Sliding"}],
           "lists": {"dw_spec_glass": ["5mm Clear", "6mm Toughened"], "dw_color_types": ["Powder Coat"],
                     "dw_series": ["Slimline"]}}
    line = qd.clean_line({"description": "Bedroom sliding window", "qty": 2, "width": 1500, "height": 1200,
                          "unit": "mm", "typology": "t-01",
                          "specs": {"glass": "6mm toughened", "series": "Super Series", "location": "Bedroom 2"}}, ctx)
    assert line["typology"] == "T-01" and line["w"] == 1500 and line["h"] == 1200 and line["dim_unit"] == "mm"
    assert line["specs"] == {"glass": "6mm Toughened", "location": "Bedroom 2"}
    assert line["unmatched"] == ["series: Super Series"]                     # left out, shown to the rep
    feet = qd.clean_line({"description": "Kitchen window", "width": 4, "height": 3, "unit": "ft"}, ctx)
    assert feet["w"] == 1219 and feet["h"] == 914


def test_map_lines_in_square_feet():
    ctx = {"division": "MAP", "lists": {"map_finishes": ["Marmarino", "Lime Wash"]}}
    wall = qd.clean_line({"description": "Living room wall", "width": 12, "height": 10, "unit": "ft",
                          "finish": "lime wash"}, ctx)
    assert wall["w"] == 12 and wall["h"] == 10 and wall["specs"]["finish"] == "Lime Wash" and wall["unit"] == "sft"
    area = qd.clean_line({"description": "Lobby", "area_sft": 450, "finish": "Marmarino"}, ctx)
    assert area["qty"] == 450 and not area.get("w")


def test_the_ai_is_shown_names_never_money():
    ctx = qd.context_for("D&W", [{"code": "T-01", "name": "Sliding", "rate": 999, "cost": 555}],
                         {"dw_spec_glass": {"values": ["5mm Clear"]}, "map_finishes": {"values": ["Marmarino"]}})
    ai = FakeAI([{"description": "window"}])
    out = run(qd.read("two windows, landing price 450", ctx, client=ai))
    sent = json.dumps(ai.kw["messages"])
    assert "999" not in sent and "555" not in sent and "T-01" in sent and "5mm Clear" in sent
    assert ai.kw["tool_choice"] == {"type": "tool", "name": "make_draft"} and ai.kw["model"] == "claude-haiku-5-5"
    assert out["lines"] == [{"description": "window"}] and qd.cost_inr(out["model"], 1500, 300) < 0.5


def test_a_stock_match_shows_mrp_never_landing_price():
    item = {"sku": "ZZ-S1", "name": "ZZ Grey Sofa 3 Seater", "category": "Sofa", "mrp": 90000, "cost": 51234,
            "vendor": "ZZ Supplier", "available": 2, "price_tiers": []}
    view = qd.item_view(item)
    assert "cost" not in view and "vendor" not in view and view["mrp"] == 90000
    line = {"search": "sofa 3 seater", "description": "3 seater sofa", "specs": {"colour": "grey"}, "qty": 1}
    assert qd.score(line, item) > qd.score(line, {**item, "name": "ZZ Dining Chair", "category": "Chair"})
    qd.use(line, view)
    assert line["rate"] == 90000 and line["price_auto"] and line["status"] == "matched"
    assert qd.use({**line, "qty": 5}, view)["stock_note"] == "Only 2 free in stock"


def test_draft_matches_furniture_through_the_product_picker_only():
    calls = []
    stock = [{"sku": "ZZ-S1", "name": "ZZ Grey Sofa 3 Seater", "category": "Sofa", "mrp": 90000, "available": 0,
              "price_tiers": [], "cost": 1}]

    async def caller(method, path, params, body):
        calls.append((method, path, dict(params or {})))
        return 200, stock if "sofa" in str((params or {}).get("q", "")).lower() else []
    ai = FakeAI([{"description": "3 seater sofa", "search": "sofa 3 seater", "colour": "grey"},
                 {"description": "ZZ teak swing", "search": "teak swing"}], customer="ZZ Ravi")
    out = run(qd.draft("grey 3 seater sofa and a teak swing for ZZ Ravi", "Furniture",
                       {"division": "Furniture"}, caller, client=ai))
    assert all(m == "GET" and p == "/inventory/lookup" for m, p, _ in calls)        # nothing saved
    assert all(c[2].get("division") == "Furniture" for c in calls)
    sofa, swing = out["lines"]
    assert sofa["sku"] == "ZZ-S1" and sofa["rate"] == 90000 and sofa["stock_note"] == "Only 0 free in stock"
    assert "cost" not in json.dumps(out["lines"])
    assert swing["status"] == "needs_price" and not swing["sku"] and out["customer"] == "ZZ Ravi"


def test_form_and_line_bodies_carry_no_cost():
    f = qd.form_item({"description": "3 seater sofa", "item_name": "ZZ Grey Sofa", "sku": "ZZ-S1", "qty": 1,
                      "price_auto": True, "rate": 90000, "cost_rate": 5, "specs": {"colour": "grey", "x": 1}})
    assert f["unit_price"] == 0 and f["price_auto"] and f["specs"] == {"colour": "grey"} and "cost_rate" not in f
    typed = qd.form_item({"description": "ZZ teak swing", "qty": 1, "rate": 25000})
    assert typed["unit_price"] == 25000 and not typed["price_auto"]
    b = qd.line_body({"description": "Window", "w": 1500, "h": 1200, "typology": "T-01", "cost_rate": 450,
                      "markup": 1.6, "specs": {"glass": "5mm Clear"}}, "q1", "D&W")
    assert b["dim_unit"] == "mm" and "cost_rate" not in b and "markup" not in b and b["rate"] == 0


# ── end to end through the API ──────────────────────────────────────────────
def tok(uid, username, role):
    return {"Authorization": "Bearer " + auth_mod.create_token(uid, username, role)}


ADMIN, STAFF = tok("a1", "zzboss", "admin"), tok("s1", "zzstaff", "user")


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["quote_draft"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.setenv("TENANT_CACHE_SECONDS", "0")
    monkeypatch.setattr(po_reader, "ai_available", lambda: True)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "zzboss", "name": "ZZ Boss", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "zzstaff", "name": "ZZ Staff", "role": "user", "role_id": "r1"}])
        await db.roles.insert_one({"id": "r1", "tenant_id": T, "name": "ZZ Sales", "active": True, "permissions": [
            {"module": m, **ALL, "scope": "all"} for m in ("leads", "quotes", "inventory", "customers")]})
        await db.inventory.insert_one({"id": "i1", "tenant_id": T, "sku": "ZZ-S1", "name": "ZZ Grey Sofa 3 Seater",
                                       "category": "Sofa", "division": "Furniture", "qty": 3, "mrp": 90000,
                                       "cost": 51234, "status": "In Stock"})
        await db.go_live_picture_runs.insert_many([{"tenant_id": T, "run_key": k}
                                                  for k in (server.PARTNER_SET_RUN, server.GUARDED_SET_RUN)])
    run(seed())
    with TestClient(server.app) as client:
        yield client, db


def _script(monkeypatch, lines, **extra):
    ai = FakeAI(lines, **extra)
    monkeypatch.setattr(qd, "make_client", lambda: ai)
    return ai


def test_staff_draft_then_create_a_furniture_quotation(api, monkeypatch):
    client, db = api
    _script(monkeypatch, [{"description": "3 seater sofa", "search": "sofa", "colour": "grey", "qty": 1}],
            customer="ZZ Ravi", phone="9876500011")
    r = client.post("/api/quote-drafts/read", json={"text": "ZZ Ravi 9876500011 wants the grey sofa",
                                                   "division": "Furniture"}, headers=STAFF)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["lines"][0]["sku"] == "ZZ-S1" and d["lines"][0]["rate"] == 90000
    assert "51234" not in r.text and "tokens_in" not in d
    assert run(db.quotes.count_documents({})) == 0                       # reading saves nothing
    c = client.post("/api/quote-drafts/create", json={"draft": d}, headers=STAFF)
    assert c.status_code == 200 and c.json()["ok"], c.text
    q = run(db.quotes.find_one({"id": c.json()["quote_id"]}, {"_id": 0}))
    assert q["customer"] == "ZZ Ravi" and q["division"] == "Furniture" and q["tenant_id"] == T
    lines = run(db.quote_lines.find({"quote_id": q["id"]}, {"_id": 0}).to_list(10))
    assert len(lines) == 1 and lines[0]["sku"] == "ZZ-S1" and lines[0]["rate"] == 90000
    kinds = [x["kind"] for x in run(db.assistant_log.find({}, {"_id": 0}).to_list(10))]
    assert kinds == ["quote_draft", "quote_draft_create"]


def test_create_needs_a_customer_and_the_quotes_grant(api):
    client, db = api
    out = client.post("/api/quote-drafts/create", json={"draft": {"division": "Furniture", "lines": [
        {"description": "ZZ chair", "rate": 1000}]}}, headers=STAFF).json()
    assert out["ok"] is False and run(db.quotes.count_documents({})) == 0
    run(db.roles.update_one({"id": "r1"}, {"$set": {"permissions": [{"module": "leads", **ALL, "scope": "all"}]}}))
    assert client.post("/api/quote-drafts/read", json={"text": "sofa"}, headers=STAFF).status_code == 403


def test_dw_openings_are_priced_from_a_price_list_only_for_price_list_users(api, monkeypatch):
    client, db = api
    _script(monkeypatch, [{"description": "Bedroom sliding window", "width": 1500, "height": 1200, "unit": "mm",
                           "qty": 1}], customer="ZZ Rao")
    staff = client.post("/api/quote-drafts/read", json={"text": "one window 1500 by 1200", "division": "D&W"},
                        headers=STAFF).json()
    assert staff["dw_pricing"] is False and staff["lines"][0]["dim_unit"] == "mm"
    staff["dw_pricing"] = True                       # the client can't switch pricing on: the server decides
    seen = []
    real = server._ask_caller

    def spy(request):
        call = real(request)

        async def wrapped(method, path, params=None, body=None):
            seen.append(path)
            return await call(method, path, params, body)
        return wrapped
    monkeypatch.setattr(server, "_ask_caller", spy)
    out = client.post("/api/quote-drafts/create", json={"draft": staff}, headers=STAFF).json()
    assert out["ok"] and out["lines_added"] == 1 and out["priced"] is None
    assert not any("price-list" in p for p in seen)
    admin = client.post("/api/quote-drafts/read", json={"text": "one window", "division": "D&W"},
                        headers=ADMIN).json()
    assert admin["dw_pricing"] is True


def test_status_and_daily_limit(api, monkeypatch):
    client, db = api
    st = client.get("/api/quote-drafts/status", headers=STAFF).json()
    assert st["ai"] is True and st["used_today"] == 0 and st["divisions"] == ["Furniture", "MAP", "D&W"]
    monkeypatch.setattr(qd, "DAILY_LIMIT", 0)
    assert client.post("/api/quote-drafts/read", json={"text": "sofa"}, headers=STAFF).status_code == 429


# ── step 2: a photo of the requirement ──────────────────────────────────────
def _png(w=40, h=30):
    import io
    import os
    from PIL import Image
    buf = io.BytesIO()
    Image.frombytes("RGB", (w, h), os.urandom(w * h * 3)).save(buf, "PNG")       # noise: a photo that is big
    return buf.getvalue()


def test_a_photo_is_read_on_the_photo_model_with_the_same_rules():
    ctx = {"division": "D&W", "typologies": [{"code": "T-01", "name": "2 Track Sliding"}], "lists": {}}
    ai = FakeAI([{"description": "Bedroom window", "width": 1800, "height": 1500}])
    out = run(qd.read("", ctx, client=ai, photo=(b"\xff\xd8\xffzz", "image/jpeg")))
    content = ai.kw["messages"][0]["content"]
    assert content[0]["type"] == "image" and content[0]["source"]["media_type"] == "image/jpeg"
    assert "read the attached photo" in content[1]["text"] and "T-01" in content[1]["text"]
    assert ai.kw["model"] == out["model"] == "claude-sonnet-5-5"
    assert "Ignore any prices" in ai.kw["system"][0]["text"]
    pdf = FakeAI([])
    run(qd.read("bedroom", ctx, client=pdf, photo=(b"%PDF-1.4", "application/pdf")))
    assert pdf.kw["messages"][0]["content"][0]["type"] == "document"
    typed = FakeAI([])
    run(qd.read("two windows", ctx, client=typed))
    assert typed.kw["model"] == "claude-haiku-5-5" and isinstance(typed.kw["messages"][0]["content"], str)


def test_photo_endpoint_reads_and_keeps_nothing(api, monkeypatch):
    client, db = api
    ai = _script(monkeypatch, [{"description": "3 seater sofa", "search": "sofa", "qty": 1}], customer="ZZ Photo")
    r = client.post("/api/quote-drafts/read-photo", files={"file": ("sheet.png", _png(400, 300), "image/png")},
                    data={"division": "Furniture", "text": "for the hall"}, headers=STAFF)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["from_photo"] is True and d["lines"][0]["sku"] == "ZZ-S1" and "51234" not in r.text
    assert ai.kw["model"] == "claude-sonnet-5-5"
    assert ai.kw["messages"][0]["content"][0]["source"]["media_type"] == "image/jpeg"     # re-encoded, metadata gone
    sent = ai.kw["messages"][0]["content"][0]["source"]["data"]
    assert len(sent) > 20000
    for coll in run(db.list_collection_names()):                                          # the photo isn't kept
        for doc in run(db[coll].find({}, {"_id": 0}).to_list(1000)):
            assert sent[:4000] not in json.dumps(doc, default=str), coll
    log = run(db.assistant_log.find_one({"kind": "quote_draft"}, {"_id": 0}))
    assert log["source"] == "photo" and log["model"] == "claude-sonnet-5-5" and "data" not in json.dumps(log)
    bad = client.post("/api/quote-drafts/read-photo", files={"file": ("x.txt", b"hello there", "text/plain")},
                      headers=STAFF)
    assert bad.status_code == 415
    monkeypatch.setattr(qd, "PHOTO_MAX_BYTES", 100)
    big = client.post("/api/quote-drafts/read-photo", files={"file": ("big.png", _png(300, 300), "image/png")},
                      headers=STAFF)
    assert big.status_code == 413
    c = client.post("/api/quote-drafts/create", json={"draft": d}, headers=STAFF).json()
    assert c["ok"]
    act = run(db.activities.find_one({"action": "drafted"}, {"_id": 0})) or {}
    assert "photo" in json.dumps(act)


# ── step 3: learning from the rep's swaps ───────────────────────────────────
def test_words_are_kept_as_said_and_the_longest_learned_term_wins():
    assert qd.term_of("L-sofa") == "l sofa" and qd.term_of("Bedroom sliding window", "Bedroom") == "sliding window"
    mem = [{"kind": "item", "term": "sofa", "value": "ZZ-S1", "count": 9},
           {"kind": "item", "term": "l sofa", "value": "ZZ-L1", "count": 1},
           {"kind": "finish", "term": "venetian", "value": "Marmarino"}]
    assert qd.recall(mem, "item", "L sofa grey")["value"] == "ZZ-L1"
    assert qd.recall(mem, "item", "sofa 3 seater")["value"] == "ZZ-S1"
    assert qd.recall(mem, "item", "dining table") is None and qd.recall(None, "item", "sofa") is None
    assert qd.recall(mem, "finish", "Venetian plaster")["value"] == "Marmarino"


def test_learned_finish_and_typology_apply_and_corrections_are_only_real_swaps():
    m = {"division": "MAP", "lists": {"map_finishes": ["Marmarino", "Lime Wash"]}}
    line = qd.clean_line({"description": "Hall wall", "finish": "venetian", "area_sft": 200}, m,
                         [{"kind": "finish", "term": "venetian", "value": "Marmarino"}])
    assert line["specs"]["finish"] == "Marmarino" and line["learned"] and line["ai_pick"] == "Marmarino"
    gone = qd.clean_line({"description": "Hall wall", "finish": "venetian"}, m,
                         [{"kind": "finish", "term": "venetian", "value": "Old Finish"}])    # no longer in the list
    assert not gone.get("learned")
    dw = {"division": "D&W", "typologies": [{"code": "T-01"}, {"code": "T-02"}], "lists": {}}
    w = qd.clean_line({"description": "Kitchen slider window", "group": "Kitchen", "typology": "T-01"}, dw,
                      [{"kind": "typology", "term": "slider window", "value": "t-02"}])
    assert w["typology"] == "T-02" and w["learned"] and w["said"] == "slider window"
    lines = [{"said": "l sofa", "ai_pick": "ZZ-S1", "sku": "ZZ-L1", "item_name": "ZZ L Sectional"},   # swapped
             {"said": "dining table", "ai_pick": "ZZ-D1", "sku": "ZZ-D1"},                            # kept
             {"said": "swing", "ai_pick": "ZZ-W1", "sku": ""}]                                        # cleared
    assert qd.corrections({"division": "Furniture", "lines": lines}) == [
        {"kind": "item", "term": "l sofa", "value": "ZZ-L1", "label": "ZZ L Sectional"}]
    assert qd.corrections({"division": "D&W", "lines": [{"said": "slider", "ai_pick": "", "typology": "T-02"}]}) == [
        {"kind": "typology", "term": "slider", "value": "T-02", "label": "T-02"}]


def test_a_swap_teaches_the_next_draft_for_the_whole_company(api, monkeypatch):
    client, db = api
    run(db.inventory.insert_one({"id": "i2", "tenant_id": T, "sku": "ZZ-L1", "name": "ZZ Corner Sectional",
                                 "category": "Sectional", "division": "Furniture", "qty": 2, "mrp": 150000,
                                 "cost": 80000, "status": "In Stock"}))
    _script(monkeypatch, [{"description": "L sofa in grey", "search": "L sofa", "qty": 1}], customer="ZZ Ravi")
    first = client.post("/api/quote-drafts/read", json={"text": "L sofa grey", "division": "Furniture"},
                        headers=STAFF).json()
    ln = first["lines"][0]
    assert ln["sku"] == "ZZ-S1" and ln["ai_pick"] == "ZZ-S1" and not ln.get("learned")
    ln.update(sku="ZZ-L1", item_name="ZZ Corner Sectional", rate=150000, price_auto=True)   # the rep's swap
    made = client.post("/api/quote-drafts/create", json={"draft": first}, headers=STAFF).json()
    assert made["ok"] and made["learned"] == [{"kind": "item", "term": "l sofa", "label": "ZZ Corner Sectional"}]
    row = run(db.quote_draft_memory.find_one({}, {"_id": 0}))
    assert row["tenant_id"] == T and row["value"] == "ZZ-L1" and row["division"] == "Furniture" and "cost" not in row
    again = client.post("/api/quote-drafts/read", json={"text": "another L sofa", "division": "Furniture"},
                        headers=ADMIN).json()
    assert again["lines"][0]["sku"] == "ZZ-L1" and again["lines"][0]["learned"] is True
    assert again["lines"][0]["options"][0]["learned"] is True and "80000" not in json.dumps(again)
    # a made-up code in a tampered draft is never learned
    fake = {**first, "lines": [{**ln, "said": "teak swing", "sku": "ZZ-NOPE", "ai_pick": ""}]}
    out = client.post("/api/quote-drafts/create", json={"draft": fake}, headers=STAFF).json()
    assert out["learned"] == [] and run(db.quote_draft_memory.count_documents({})) == 1
    listed = client.get("/api/quote-drafts/memory?division=Furniture", headers=STAFF).json()
    assert [r["term"] for r in listed["rows"]] == ["l sofa"] and listed["can_remove"] is False
    rid = listed["rows"][0]["id"]
    assert client.delete(f"/api/quote-drafts/memory/{rid}", headers=STAFF).status_code == 403
    assert client.delete(f"/api/quote-drafts/memory/{rid}", headers=ADMIN).status_code == 200
    assert run(db.quote_draft_memory.count_documents({})) == 0
