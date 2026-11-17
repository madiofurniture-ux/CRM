"""Configurable forms: the engine (forms.py), the admin routes and the Leads save path.

HTTP-level on the real app with an in-memory database and synthetic data only."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import forms  # noqa: E402
import server  # noqa: E402

STRICT_ROLES = True
TENANT = server.DEFAULT_TENANT
OTHER = "other-co"
NOW = "2026-10-01T00:00:00+00:00"
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


def _user(uid, username, role="user", tenant=TENANT, **extra):
    return {"id": uid, "tenant_id": tenant, "username": username, "name": username.title(), "role": role,
            "pin_hash": "x", "icon": "XX", "color": "#333333", "pages": [], "created_at": NOW, **extra}


WHO = {"boss": ("adm", "admin"), "rep": ("rep", "user"), "junior": ("jun", "user"), "outsider": ("out", "admin")}


async def _seed(db):
    await db.users.insert_many([
        _user("adm", "boss", "admin", pages=None),
        _user("rep", "rep", role_id="r-sales"),
        _user("jun", "junior", role_id="r-junior"),
        _user("out", "outsider", "admin", tenant=OTHER, pages=None),
    ])
    full = [grant("leads", "view", "create", "edit"), grant("customers", "view", "create", "edit")]
    await db.roles.insert_many([
        {"id": "r-sales", "tenant_id": TENANT, "name": "Sales", "permissions": full},
        {"id": "r-junior", "tenant_id": TENANT, "name": "Junior", "permissions": full},
    ])
    await db.custom_field_defs.insert_many([
        {"id": "cf1", "tenant_id": TENANT, "entity": "lead", "key": "site_visit", "label": "Site visit", "type": "select",
         "options": ["Done", "Pending"], "active": True, "order": 0},
        {"id": "cf2", "tenant_id": TENANT, "entity": "lead", "key": "house_no", "label": "House no", "type": "text",
         "active": True, "order": 1},
    ])


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["forms"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(_seed(db))
    return TestClient(server.app), db


def _do(client, who, method, path, body=None):
    uid, role = WHO[who]
    headers = {"Authorization": "Bearer " + auth.create_token(uid, who, role)}
    return client.request(method, path, headers=headers, **({"json": body} if body is not None else {}))


def lead(**extra):
    # first_name/surname/location: the default Quick Add layout now marks these required once published
    # (matching the full New Lead form), so a realistic payload carries them too.
    return {"date": "2026-10-01", "name": "Test Lead", "first_name": "Test", "surname": "Lead", "phone": "9000000001",
            "source": "Walk-in", "reference": "Walk-in", "division": "Furniture", "location": "Kondapur", **extra}


def cfg():
    """The built-in layout, as the admin would start from it."""
    return forms.default_config("lead")


def field(c, key):
    return next(f for f in c["fields"] if f["key"] == key)


def require(c, key):
    f = field(c, key)
    f["required"], f["quick"] = True, True          # a required field must be reachable on Quick Add
    return f


def publish(client, c, division="", who="boss"):
    r = _do(client, who, "PUT", "/api/forms/lead/draft", {"division": division, "config": c})
    assert r.status_code == 200, r.text
    r = _do(client, who, "POST", f"/api/forms/lead/publish?division={division}")
    assert r.status_code == 200, r.text
    return r.json()


# ── engine: the config itself ─────────────────────────────────────────────────

def test_the_default_layout_is_valid_and_has_quick_and_detail_fields():
    c = forms.validate_config("lead", cfg(), [], set())
    quick = [f["key"] for f in forms.view_for(c, "quick", "", True, [])]
    detail = [f["key"] for f in forms.view_for(c, "detail", "", True, [])]
    # "name" rides along hidden (auto-composed from first_name+surname) — see forms.DEFAULTS["lead"].
    assert quick[:4] == ["name", "first_name", "surname", "phone"] and set(quick) < set(detail)
    assert "location" in quick               # mandatory on Quick Add too, matching the full New Lead form
    assert "email" in detail and "email" not in quick


def test_surname_is_not_required_on_the_default_layout():
    c = forms.validate_config("lead", cfg(), [], set())
    by_key = {f["key"]: f for f in c["fields"]}
    assert by_key["first_name"]["required"] is True
    assert not by_key["surname"]["required"]


def test_protected_and_unknown_fields_cannot_be_put_on_a_form():
    for bad in ("tenant_id", "stage", "assigned_to", "customer_id", "id"):
        c = cfg()
        c["fields"].append({**field(c, "email"), "key": bad})
        with pytest.raises(forms.FormConfigError):
            forms.validate_config("lead", c, [], set())
    c = cfg()
    c["fields"].append({**field(c, "email"), "key": "invented_field"})
    with pytest.raises(forms.FormConfigError):
        forms.validate_config("lead", c, [], set())


def test_a_field_the_model_requires_cannot_be_made_optional_or_switched_off():
    c = cfg()
    field(c, "phone")["required"] = False
    with pytest.raises(forms.FormConfigError):
        forms.validate_config("lead", c, [], set())
    c = cfg()
    field(c, "source")["enabled"] = False
    with pytest.raises(forms.FormConfigError):
        forms.validate_config("lead", c, [], set())


def test_a_form_needs_a_quick_field_and_a_known_role():
    c = cfg()
    for f in c["fields"]:
        f["quick"] = False
    with pytest.raises(forms.FormConfigError):
        forms.validate_config("lead", c, [], set())
    c = cfg()
    field(c, "email")["edit_roles"] = ["ghost-role"]
    with pytest.raises(forms.FormConfigError):
        forms.validate_config("lead", c, [], {"r-sales"})


# ── admin routes ──────────────────────────────────────────────────────────────

def test_only_an_administrator_can_build_or_publish(world):
    client, _ = world
    for who in ("rep", "junior"):
        assert _do(client, who, "PUT", "/api/forms/lead/draft", {"config": cfg()}).status_code == 403
        assert _do(client, who, "POST", "/api/forms/lead/publish").status_code == 403
        assert _do(client, who, "GET", "/api/forms/lead/admin").status_code == 403


def test_a_draft_changes_nothing_until_it_is_published(world):
    client, _ = world
    c = cfg()
    require(c, "email")
    assert _do(client, "boss", "PUT", "/api/forms/lead/draft", {"config": c}).status_code == 200
    assert _do(client, "rep", "POST", "/api/leads", lead()).status_code == 200      # email still optional
    assert _do(client, "rep", "GET", "/api/forms/lead/config?mode=quick").json()["configured"] is False


def test_publish_audits_and_versions_and_restore_goes_back_through_a_draft(world):
    client, db = world
    v1 = publish(client, cfg())
    c2 = cfg()
    require(c2, "email")
    v2 = publish(client, c2)
    assert (v1["version"], v2["version"]) == (1, 3) or v2["version"] > v1["version"]
    adm = _do(client, "boss", "GET", "/api/forms/lead/admin").json()
    assert adm["published"]["id"] == v2["id"] and {h["status"] for h in adm["history"]} == {"published", "superseded"}
    assert _do(client, "rep", "POST", "/api/leads", lead()).status_code == 422          # email now required
    r = _do(client, "boss", "POST", f"/api/forms/lead/restore?version={v1['version']}")
    assert r.status_code == 200 and r.json()["status"] == "draft"
    assert _do(client, "rep", "POST", "/api/leads", lead(phone="9000000002")).status_code == 422   # not live until published
    assert _do(client, "boss", "POST", "/api/forms/lead/publish").status_code == 200
    assert _do(client, "rep", "POST", "/api/leads", lead(phone="9000000003")).status_code == 200
    actions = {a["action"] for a in asyncio.run(db.audit_log.find({}).to_list(100))}
    assert {"form.draft_saved", "form.published", "form.restored"} <= actions


def test_publishing_with_no_draft_is_refused(world):
    client, _ = world
    assert _do(client, "boss", "POST", "/api/forms/lead/publish").status_code == 404


def test_another_company_never_sees_or_uses_this_form(world):
    client, db = world
    c = cfg()
    require(c, "email")
    publish(client, c)
    assert _do(client, "outsider", "GET", "/api/forms/lead/admin").json()["published"] is None
    assert asyncio.run(db.form_configs.count_documents({"tenant_id": OTHER})) == 0
    assert _do(client, "outsider", "POST", "/api/forms/lead/publish").status_code == 404


def test_unknown_module_and_bad_division_are_refused(world):
    client, _ = world
    assert _do(client, "boss", "GET", "/api/forms/nonsense/admin").status_code == 404
    assert _do(client, "boss", "GET", "/api/forms/lead/admin?division=Bogus").status_code == 400


# ── the person's view ─────────────────────────────────────────────────────────

def test_quick_shows_the_short_list_and_detail_shows_every_field(world):
    client, _ = world
    q = _do(client, "rep", "GET", "/api/forms/lead/config?mode=quick").json()
    d = _do(client, "rep", "GET", "/api/forms/lead/config?mode=detail").json()
    assert {f["key"] for f in q["fields"]} < {f["key"] for f in d["fields"]}
    assert _do(client, "rep", "GET", "/api/forms/lead/config?mode=weird").status_code == 400


def test_a_role_limit_hides_a_field_and_marks_another_read_only(world):
    client, _ = world
    c = cfg()
    field(c, "email")["visible_roles"] = ["r-sales"]
    field(c, "location")["edit_roles"] = ["r-sales"]
    publish(client, c)
    jun = {f["key"]: f for f in _do(client, "junior", "GET", "/api/forms/lead/config?mode=detail").json()["fields"]}
    rep = {f["key"]: f for f in _do(client, "rep", "GET", "/api/forms/lead/config?mode=detail").json()["fields"]}
    assert "email" not in jun and rep["email"]["editable"]
    assert jun["location"]["editable"] is False and rep["location"]["editable"] is True



def test_quick_add_takes_source_division_and_priority_from_master_data(world):
    client, _ = world
    q = {f["key"]: f for f in _do(client, "rep", "GET", "/api/forms/lead/config?mode=quick").json()["fields"]}
    assert q["source"]["type"] == "select" and q["source"]["options"] == server.PICKLISTS["lead_sources"][1]
    assert q["source"]["options_source"] == "picklist:lead_sources"
    assert q["division"]["type"] == "select" and q["division"]["options"] == ["Furniture", "MAP", "D&W"]
    d = {f["key"]: f for f in _do(client, "rep", "GET", "/api/forms/lead/config?mode=detail").json()["fields"]}
    assert d["priority"]["options"] == ["Low", "Medium", "High", "Hot"]


def test_an_edited_master_data_list_shows_on_the_form_and_form_builder_choices_still_win(world):
    client, _ = world
    r = _do(client, "boss", "PUT", "/api/picklists/lead_sources", {"values": ["Walk-in", "Architect", "Expo"]})
    assert r.status_code == 200, r.text
    q = {f["key"]: f for f in _do(client, "rep", "GET", "/api/forms/lead/config?mode=quick").json()["fields"]}
    assert q["source"]["options"] == ["Walk-in", "Architect", "Expo"]
    c = cfg()
    field(c, "source")["options"] = ["Walk-in", "Expo"]
    publish(client, c)
    q = {f["key"]: f for f in _do(client, "rep", "GET", "/api/forms/lead/config?mode=quick").json()["fields"]}
    assert q["source"]["options"] == ["Walk-in", "Expo"] and "options_source" not in q["source"]


def test_an_empty_master_data_list_leaves_the_field_free_text(world):
    client, _ = world
    assert _do(client, "boss", "PUT", "/api/picklists/lead_sources", {"values": []}).status_code == 200
    q = {f["key"]: f for f in _do(client, "rep", "GET", "/api/forms/lead/config?mode=quick").json()["fields"]}
    assert not q["source"].get("options") and q["source"]["type"] != "select"

# ── the save path ─────────────────────────────────────────────────────────────

def test_with_nothing_published_the_lead_save_is_unchanged(world):
    client, _ = world
    r = _do(client, "rep", "POST", "/api/leads", lead())
    assert r.status_code == 200
    assert _do(client, "rep", "PUT", f"/api/leads/{r.json()['id']}", {"email": "a@example.com"}).status_code == 200


def test_required_and_option_rules_apply_on_create(world):
    client, _ = world
    c = cfg()
    require(c, "location")
    field(c, "priority")["options"] = ["Low", "High"]
    publish(client, c)
    assert _do(client, "rep", "POST", "/api/leads", lead(location="")).status_code == 422
    assert _do(client, "rep", "POST", "/api/leads", lead(location="Kondapur", priority="Medium")).status_code == 422
    assert _do(client, "rep", "POST", "/api/leads", lead(location="Kondapur", priority="High")).status_code == 200


def test_a_partial_update_leaves_omitted_fields_and_other_required_fields_alone(world):
    client, _ = world
    lid = _do(client, "rep", "POST", "/api/leads", lead(email="keep@example.com", location="Gachibowli")).json()["id"]
    c = cfg()
    require(c, "next_action")            # an existing record lacks it
    publish(client, c)
    r = _do(client, "rep", "PUT", f"/api/leads/{lid}", {"remarks": "Called back"})
    assert r.status_code == 200, r.text                    # ordinary edits are not blocked by a newly required field
    got = {x["id"]: x for x in _do(client, "rep", "GET", "/api/leads").json()}[lid]
    assert got["email"] == "keep@example.com" and got["location"] == "Gachibowli" and got["remarks"] == "Called back"
    assert _do(client, "rep", "PUT", f"/api/leads/{lid}", {"next_action": ""}).status_code == 422   # but clearing a required one is


def test_a_read_only_field_and_a_role_limited_field_reject_edits(world):
    client, _ = world
    lid = _do(client, "rep", "POST", "/api/leads", lead(location="Old")).json()["id"]
    c = cfg()
    field(c, "location")["edit_roles"] = ["r-sales"]
    field(c, "email")["readonly"] = True
    publish(client, c)
    assert _do(client, "junior", "PUT", f"/api/leads/{lid}", {"location": "New"}).status_code == 403
    assert _do(client, "rep", "PUT", f"/api/leads/{lid}", {"location": "New"}).status_code == 200
    assert _do(client, "rep", "PUT", f"/api/leads/{lid}", {"email": "x@example.com"}).status_code == 403
    assert _do(client, "boss", "PUT", f"/api/leads/{lid}", {"email": "x@example.com"}).status_code == 403   # read-only binds everyone
    # a client that resends the whole record is not blamed for fields it did not change
    full = {"location": "New", "email": ""}
    assert _do(client, "junior", "PUT", f"/api/leads/{lid}", full).status_code == 200


def test_conditional_required_and_conditional_show(world):
    client, _ = world
    c = cfg()
    field(c, "next_action")["required_if"] = {"field": "priority", "op": "eq", "value": "Hot"}
    field(c, "whatsapp")["show_if"] = {"field": "email", "op": "nonblank", "value": None}
    publish(client, c)
    assert _do(client, "rep", "POST", "/api/leads", lead(priority="Hot")).status_code == 422
    assert _do(client, "rep", "POST", "/api/leads", lead(priority="Hot", next_action="Call")).status_code == 200
    assert _do(client, "rep", "POST", "/api/leads", lead(phone="9000000005", priority="Low")).status_code == 200
    # a hidden field cannot be filled through the API either
    assert _do(client, "rep", "POST", "/api/leads", lead(phone="9000000006", whatsapp="9000000007")).status_code == 422
    assert _do(client, "rep", "POST", "/api/leads",
               lead(phone="9000000008", whatsapp="9000000009", email="a@example.com")).status_code == 200


def test_custom_fields_validate_merge_and_never_lose_values(world):
    client, _ = world
    c = cfg()
    c["fields"].append({**field(c, "email"), "key": "custom:site_visit", "source": "custom", "label": "Site visit", "type": "select",
                        "options": [], "required": False, "quick": False, "order": 99, "section": "notes"})
    publish(client, c)
    lid = _do(client, "rep", "POST", "/api/leads", lead(custom_fields={"site_visit": "Done", "house_no": "12-3"})).json()["id"]
    assert _do(client, "rep", "POST", "/api/leads", lead(phone="9000000011", custom_fields={"site_visit": "Maybe"})).status_code == 422
    assert _do(client, "rep", "POST", "/api/leads", lead(phone="9000000012", custom_fields={"nope": "x"})).status_code == 422
    assert _do(client, "rep", "PUT", f"/api/leads/{lid}", {"custom_fields": {"site_visit": "Pending"}}).status_code == 200
    got = {x["id"]: x for x in _do(client, "rep", "GET", "/api/leads").json()}[lid]
    assert got["custom_fields"] == {"site_visit": "Pending", "house_no": "12-3"}           # the other value survived


def test_records_missing_or_carrying_unknown_attributes_still_save(world):
    client, db = world
    asyncio.run(db.leads.insert_one({"id": "old1", "tenant_id": TENANT, "name": "Legacy", "phone": "9000000020", "date": "2025-01-01",
                                     "stage": "New", "source": "Walk-in", "reference": "x", "mystery_attr": {"a": 1}}))
    publish(client, cfg())
    assert _do(client, "rep", "PUT", "/api/leads/old1", {"remarks": "ok"}).status_code == 200
    row = asyncio.run(db.leads.find_one({"id": "old1"}))
    assert row["mystery_attr"] == {"a": 1}


def test_the_form_cannot_unlock_protected_fields(world):
    client, _ = world
    publish(client, cfg())
    lid = _do(client, "rep", "POST", "/api/leads", lead()).json()["id"]
    r = _do(client, "rep", "PUT", f"/api/leads/{lid}", {"tenant_id": OTHER, "id": "hijack"})
    assert r.status_code == 200
    got = {x["id"]: x for x in _do(client, "rep", "GET", "/api/leads").json()}
    assert lid in got and got[lid]["tenant_id"] == TENANT and "hijack" not in got


def test_a_division_form_overrides_the_all_divisions_form(world):
    client, _ = world
    base = cfg()
    publish(client, base)
    mine = cfg()
    require(mine, "email")
    publish(client, mine, division="MAP")
    assert _do(client, "rep", "POST", "/api/leads", lead(division="Furniture")).status_code == 200
    assert _do(client, "rep", "POST", "/api/leads", lead(phone="9000000030", division="MAP")).status_code == 422


# ── Customers use the same engine and hook ────────────────────────────────────────────────────────

def customer(**extra):
    return {"name": "Test Customer", "phone": "9000100001", "division": "Furniture", **extra}


def cpublish(client, c, division=""):
    assert _do(client, "boss", "PUT", "/api/forms/customer/draft", {"division": division, "config": c}).status_code == 200
    r = _do(client, "boss", "POST", f"/api/forms/customer/publish?division={division}")
    assert r.status_code == 200, r.text


def test_customer_protected_fields_are_not_offered_or_accepted():
    keys = {c["key"] for c in forms.catalog("customer")}
    assert not keys & {"code", "balance", "lifetime_value", "first_sale_id", "customer_since", "lead_id", "stage", "lat", "lng", "tenant_id"}
    assert {"name", "phone", "address", "gstin", "alt_phone", "maps_url"} <= keys
    c = forms.default_config("customer")
    c["fields"].append({**c["fields"][0], "key": "balance"})
    with pytest.raises(forms.FormConfigError):
        forms.validate_config("customer", c, [], set())


def test_customer_quick_and_detail_views(world):
    client, _ = world
    q = {f["key"] for f in _do(client, "rep", "GET", "/api/forms/customer/config?mode=quick").json()["fields"]}
    d = {f["key"] for f in _do(client, "rep", "GET", "/api/forms/customer/config?mode=detail").json()["fields"]}
    assert q == {"name", "phone", "division", "email"} and q < d and "gstin" in d


def test_customer_form_rules_apply_on_create_and_partial_edit(world):
    client, _ = world
    c = forms.default_config("customer")
    f = next(x for x in c["fields"] if x["key"] == "gstin")
    f["required"], f["quick"] = True, True
    cpublish(client, c)
    assert _do(client, "rep", "POST", "/api/customers", customer()).status_code == 422
    r = _do(client, "rep", "POST", "/api/customers", customer(gstin="36ABCDE1234F1Z5", address="Kondapur"))
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    code = r.json()["code"]
    assert _do(client, "rep", "PUT", f"/api/customers/{cid}", {"remarks": "VIP"}).status_code == 200
    got = {x["id"]: x for x in _do(client, "rep", "GET", "/api/customers").json()}[cid]
    assert got["address"] == "Kondapur" and got["gstin"] == "36ABCDE1234F1Z5" and got["code"] == code


def test_customer_role_limit_and_readonly(world):
    client, _ = world
    cid = _do(client, "rep", "POST", "/api/customers", customer(address="Old")).json()["id"]
    c = forms.default_config("customer")
    next(x for x in c["fields"] if x["key"] == "address")["edit_roles"] = ["r-sales"]
    next(x for x in c["fields"] if x["key"] == "company")["readonly"] = True
    cpublish(client, c)
    assert _do(client, "junior", "PUT", f"/api/customers/{cid}", {"address": "New"}).status_code == 403
    assert _do(client, "rep", "PUT", f"/api/customers/{cid}", {"address": "New"}).status_code == 200
    assert _do(client, "boss", "PUT", f"/api/customers/{cid}", {"company": "Acme"}).status_code == 403


def test_a_customer_form_cannot_change_money_or_numbering_through_the_api(world):
    client, _ = world
    cpublish(client, forms.default_config("customer"))
    cid = _do(client, "rep", "POST", "/api/customers", customer()).json()["id"]
    before = {x["id"]: x for x in _do(client, "rep", "GET", "/api/customers").json()}[cid]
    _do(client, "rep", "PUT", f"/api/customers/{cid}", {"code": "C-9999", "remarks": "x"})
    after = {x["id"]: x for x in _do(client, "rep", "GET", "/api/customers").json()}[cid]
    assert after["code"] == before["code"]


def test_customer_and_lead_forms_are_independent_and_company_scoped(world):
    client, db = world
    c = forms.default_config("customer")
    next(x for x in c["fields"] if x["key"] == "address")["required"] = True
    next(x for x in c["fields"] if x["key"] == "address")["quick"] = True
    cpublish(client, c)
    assert _do(client, "rep", "POST", "/api/leads", lead()).status_code == 200            # the lead form is unaffected
    assert _do(client, "outsider", "GET", "/api/forms/customer/admin").json()["published"] is None
    assert asyncio.run(db.form_configs.count_documents({"tenant_id": OTHER})) == 0


# ── Projects ──────────────────────────────────────────────────────────────────────────────────────

def project_body(**extra):
    return {"project_no": "PRJ-T1", "customer": "Test Customer", "division": "Furniture", **extra}


def ppublish(client, c):
    assert _do(client, "boss", "PUT", "/api/forms/project/draft", {"config": c}).status_code == 200
    r = _do(client, "boss", "POST", "/api/forms/project/publish")
    assert r.status_code == 200, r.text


def test_project_money_ownership_and_links_cannot_be_on_a_form():
    keys = {c["key"] for c in forms.catalog("project")}
    assert not keys & {"project_no", "customer", "customer_id", "division", "value", "paid", "tax_total", "estimated_value",
                       "budgeted_petty_cash", "incentive_total", "next_payment_due", "partner_name", "assigned_engineer", "costing", "stage"}
    assert {"project_name", "project_type", "site_address", "start_date", "target_date", "remarks"} <= keys
    c = forms.default_config("project")
    c["fields"].append({**c["fields"][0], "key": "incentive_total"})
    with pytest.raises(forms.FormConfigError):
        forms.validate_config("project", c, [], set())


def test_project_form_needs_no_quick_fields_but_lists_detail_fields(world):
    client, _ = world
    forms.validate_config("project", forms.default_config("project"), [], set())
    d = {f["key"] for f in _do(client, "boss", "GET", "/api/forms/project/config?mode=detail").json()["fields"]}
    assert {"project_name", "site_address", "remarks"} <= d


def test_project_rules_bind_creation_and_edits_without_blocking_ordinary_edits(world):
    client, db = world
    asyncio.run(db.roles.update_one({"id": "r-sales"}, {"$set": {"permissions": [grant("projects", "view", "create", "edit")]}}))
    c = forms.default_config("project")
    next(f for f in c["fields"] if f["key"] == "site_address")["required"] = True
    ppublish(client, c)
    assert _do(client, "boss", "POST", "/api/projects", project_body()).status_code == 422
    r = _do(client, "boss", "POST", "/api/projects", project_body(site_address="Plot 5"))
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    assert _do(client, "boss", "PUT", f"/api/projects/{pid}", {"remarks": "ok"}).status_code == 200
    got = {x["id"]: x for x in _do(client, "boss", "GET", "/api/projects").json()}[pid]
    assert got["site_address"] == "Plot 5" and got["remarks"] == "ok"
    assert _do(client, "boss", "PUT", f"/api/projects/{pid}", {"site_address": ""}).status_code in (400, 422)


def test_project_role_limited_field_rejects_other_roles(world):
    client, db = world
    asyncio.run(db.roles.update_many({"id": {"$in": ["r-sales", "r-junior"]}}, {"$set": {"permissions": [grant("projects", "view", "create", "edit")]}}))
    asyncio.run(db.projects.insert_one({"id": "p1", "tenant_id": TENANT, "project_no": "P-1", "customer": "Test Customer", "division": "Furniture",
                                        "site_address": "A", "created_at": NOW, "stage": "Survey"}))
    c = forms.default_config("project")
    next(f for f in c["fields"] if f["key"] == "site_address")["edit_roles"] = ["r-sales"]
    ppublish(client, c)
    assert _do(client, "junior", "PUT", "/api/projects/p1", {"site_address": "B"}).status_code == 403
    assert _do(client, "rep", "PUT", "/api/projects/p1", {"site_address": "B"}).status_code == 200


# ── Follow-ups ────────────────────────────────────────────────────────────────────────────────────

def test_a_follow_up_dated_beyond_a_week_still_shows_on_the_follow_ups_screen(world):
    client, _ = world
    from datetime import date, timedelta
    far = (date.today() + timedelta(days=30)).isoformat()
    lid = _do(client, "rep", "POST", "/api/leads", lead(follow_up_date=far)).json()["id"]
    s = _do(client, "rep", "GET", "/api/followups/summary").json()
    assert s["counts"]["later"] == 1 and [l["id"] for l in s["later"]] == [lid]
    assert s["counts"]["no_follow_up"] == 0


def test_a_follow_up_scheduled_from_the_lead_timeline_sets_the_lead_date_and_task(world):
    client, db = world
    from datetime import date, timedelta
    lid = _do(client, "rep", "POST", "/api/leads", lead(follow_up_date="")).json()["id"]
    day = (date.today() + timedelta(days=2)).isoformat()
    r = _do(client, "rep", "POST", f"/api/log/lead/{lid}", {"text": "Called, will revert", "next_follow_up": day})
    assert r.status_code == 200 and r.json()["follow_up_date"] == day
    s = _do(client, "rep", "GET", "/api/followups/summary").json()
    assert [l["id"] for l in s["upcoming"]] == [lid]
    task = asyncio.run(db.tasks.find_one({"ref": lid, "ref_type": "lead"}))
    assert task and task["due_date"] == day
    assert _do(client, "rep", "POST", f"/api/log/lead/{lid}", {"text": "x", "next_follow_up": "not-a-date"}).status_code == 400
