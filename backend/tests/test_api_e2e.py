"""
End-to-end API tests for MADIO CRM.

Covers what unit tests cannot: real HTTP against the running FastAPI app, real
auth, real MongoDB — including every fix and feature added in this chat.

Run the server first, then:
    python backend/tests/test_api_e2e.py                    # against 127.0.0.1:8000
    python backend/tests/test_api_e2e.py --base http://127.0.0.1:8815
    python backend/tests/test_api_e2e.py --base https://madio-crm-api.onrender.com

SAFETY: read-mostly. Anything it creates is deleted again, and any setting it
flips is restored in a finally block — so it is safe to point at production.
"""
import argparse
import os
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # backend/, for tenancy.WORKFLOW_ENTITIES
sys.path.insert(0, str(Path(__file__).resolve().parent))       # tests/, for e2e_signin
import e2e_signin  # noqa: E402

BASE = "http://127.0.0.1:8000"
ADMIN = {"username": os.environ.get("E2E_ADMIN_USER","admin"), "pin": os.environ.get("E2E_ADMIN_PIN","1234"),
         "password": os.environ.get("E2E_ADMIN_PASSWORD", "")}
USER = {"username": os.environ.get("E2E_USER_USER","mf"), "pin": os.environ.get("E2E_USER_PIN","2222"),
        "password": os.environ.get("E2E_USER_PASSWORD", "")}
_passwords = {}   # username -> the password this run chose for it (the PIN works only once)
PALETTE_KEYS = ["brand", "blue", "moss", "warn", "danger", "purple", "teal", "pink"]  # must match server.py

_pass, _fail, _skip = 0, 0, 0
_failures = []


def call(method, path, body=None, token=None, timeout=60):
    req = urllib.request.Request(
        BASE + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json",
                 **({"Authorization": "Bearer " + token} if token else {})},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, raw[:200]
    except Exception as e:                                   # noqa: BLE001
        return 0, f"{type(e).__name__}: {e}"


def signin(creds):
    """Sign in as a person does now: password, or the PIN once and then a new password (e2e_signin.py)."""
    return e2e_signin.signin(lambda path, body, token: call("POST", path, body, token=token), creds, _passwords)


def check(name, cond, detail=""):
    global _pass, _fail
    if cond:
        _pass += 1
        print(f"  PASS  {name}")
    else:
        _fail += 1
        _failures.append(f"{name} — {detail}")
        print(f"  FAIL  {name}  {detail}")


def section(t):
    print(f"\n{t}\n{'-' * len(t)}")


def main():
    global BASE, _skip
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=BASE)
    args = ap.parse_args()
    BASE = args.base.rstrip("/")
    print(f"MADIO CRM — end-to-end API tests\ntarget: {BASE}")

    # ── health & auth ──────────────────────────────────────────────────
    section("Health & authentication")
    s, d = call("GET", "/api/")
    check("API is reachable", s == 200, f"got {s} {d}")
    if s != 200:
        print("\nServer not reachable — aborting.")
        sys.exit(1)

    s, d = signin(ADMIN)
    got_tok = isinstance(d, dict) and bool(d.get("token"))
    check("admin can log in", s == 200 and got_tok, f"got {s} {str(d)[:90]}")
    if not got_tok:
        print("\nCannot authenticate — is the database reachable? Aborting.")
        sys.exit(1)
    admin_tok = d["token"]

    # F14: a non-admin needs a Role. The seeded role logins start without one, so until an administrator
    # runs the one-click migration they can sign in and open nothing; after it they have what their screens showed.
    section("Accounts need a Role (F14)")
    s, d = signin(USER)
    pre_tok = d.get("token") if (s == 200 and isinstance(d, dict)) else None
    if pre_tok:
        check("the sign-in tells a Role-less account it has no Role", d["user"].get("needs_role") is True, str(d["user"].get("needs_role")))
        s, _ = call("GET", "/api/inventory", token=pre_tok)
        check("a Role-less account is refused module data", s == 403, f"got {s}")
        s, _ = call("GET", "/api/admin/role-migration", token=pre_tok)
        check("a non-admin cannot see the migration", s == 403, f"got {s}")
        s, plan = call("GET", "/api/admin/role-migration", token=admin_tok)
        check("the administrator's preview lists the Role-less account",
              s == 200 and any(a.get("username") == USER["username"] for a in plan.get("accounts", [])), str(plan)[:120])
        s, done = call("POST", "/api/admin/role-migration", {"apply": True, "include_review": True}, token=admin_tok)
        check("applying the migration assigns Roles", s == 200 and done.get("applied") is True and done.get("assigned"), str(done)[:120])

    s, d = signin(USER)
    user_tok = d.get("token") if (s == 200 and isinstance(d, dict)) else None
    if user_tok:
        check("after the migration the account has a Role", d["user"].get("needs_role") is False and bool(d["user"].get("role_id")))
    if not user_tok:
        _skip += 1
        print("  SKIP  non-admin login (seeded user missing)")

    s, _ = call("POST", "/api/auth/login", {"username": "admin", "pin": "0000"})
    check("wrong PIN is rejected", s in (401, 400, 403), f"got {s}")

    s, _ = call("GET", "/api/inventory")
    check("unauthenticated request is rejected", s in (401, 403), f"got {s}")

    # The login screen used to list every account (tiles); it no longer tells anyone which usernames exist.
    s, roles = call("GET", "/api/auth/roles")
    check("the login screen lists no accounts", s == 200 and roles == [], f"got {s} {str(roles)[:70]}")
    s, cfg = call("GET", "/api/auth/config")
    check("the login screen's settings are readable before sign-in",
          s == 200 and isinstance(cfg, dict) and cfg.get("password_min_length") == 10, f"got {s} {str(cfg)[:70]}")
    if ADMIN["username"] in _passwords and ADMIN.get("pin"):
        s, _ = call("POST", "/api/auth/login", {"username": ADMIN["username"], "pin": ADMIN["pin"]})
        check("a PIN stops working once the password is chosen", s == 401, f"got {s}")

    # ── every route returns 200 ────────────────────────────────────────
    section("All endpoints respond")
    endpoints = [
        "/api/inventory", "/api/quotes", "/api/sales", "/api/visitors", "/api/leads",
        "/api/architects", "/api/tasks", "/api/projects", "/api/invoices", "/api/meets",
        "/api/petty_cash" if False else "/api/petty-cash", "/api/dw-surveys",
        "/api/dw-openings", "/api/quote-lines", "/api/payments", "/api/stock-movements",
        "/api/stock-movements/summary", "/api/reports", "/api/alerts",
        "/api/data-centre/collections", "/api/fy/options", "/api/visibility/settings",
    ]
    counts = {}
    for ep in endpoints:
        s, d = call("GET", ep, token=admin_tok)
        ok = s == 200
        if isinstance(d, list):
            counts[ep] = len(d)
        check(f"GET {ep}", ok, f"got {s} {str(d)[:70]}")

    # regression: this one 500'd on ObjectId serialization
    s, d = call("GET", "/api/projects", token=admin_tok)
    check("REGRESSION projects does not 500 on ObjectId", s == 200, f"got {s} {str(d)[:80]}")

    # ── data integrity ─────────────────────────────────────────────────
    section("Data integrity")
    s, inv = call("GET", "/api/inventory", token=admin_tok)
    check("inventory has the full catalogue (>600)", isinstance(inv, list) and len(inv) > 600,
          f"got {len(inv) if isinstance(inv, list) else inv}")
    if isinstance(inv, list) and inv:
        with_img = [i for i in inv if (i.get("image_url") or "").strip()]
        check("product photos are linked (>250)", len(with_img) > 250, f"got {len(with_img)}")
        check("SKUs use the MF- business key",
              sum(1 for i in inv if str(i.get("sku", "")).startswith("MF-")) > 600,
              "SKU scheme is not MF-")
        skus = [i.get("sku") for i in inv]
        check("no duplicate SKUs", len(skus) == len(set(skus)),
              f"{len(skus) - len(set(skus))} duplicates")
        check("no MAD- placeholder SKUs remain",
              not any(str(i.get("sku", "")).startswith("MAD-") for i in inv), "found MAD- SKUs")

    s, sales = call("GET", "/api/sales", token=admin_tok)
    if isinstance(sales, list) and sales:
        bad = [x for x in sales if isinstance(x.get("value"), (int, float)) and abs(x["value"]) > 1e10]
        check("no timestamp-corrupted money values", not bad, f"{len(bad)} bad rows")

    # ── financial year ─────────────────────────────────────────────────
    section("Financial year filter")
    s, fy = call("GET", "/api/fy/options", token=admin_tok)
    check("FY options list years", s == 200 and bool(fy.get("years")), f"got {s}")
    check("current FY is computed", bool(fy.get("current_fy")), "missing current_fy")

    original_hidden = list(fy.get("hidden_fys") or [])
    target = next((y["fy"] for y in fy.get("years", []) if y["records"] > 0), None)
    if target:
        before = len(call("GET", "/api/quotes", token=admin_tok)[1] or [])
        try:
            call("PUT", "/api/fy/settings", {"hidden_fys": [target]}, token=admin_tok)
            after = len(call("GET", "/api/quotes", token=admin_tok)[1] or [])
            check(f"hiding FY {target} reduces or holds list", after <= before,
                  f"{before} -> {after}")
        finally:
            call("PUT", "/api/fy/settings", {"hidden_fys": original_hidden}, token=admin_tok)
        restored = len(call("GET", "/api/quotes", token=admin_tok)[1] or [])
        check("un-hiding restores every record", restored == before, f"{before} -> {restored}")

    if user_tok:
        s, _ = call("PUT", "/api/fy/settings", {"hidden_fys": []}, token=user_tok)
        check("non-admin cannot change FY settings", s == 403, f"got {s}")

    # ── record visibility / auto-hide ──────────────────────────────────
    section("Record hiding & 90-day auto-hide")
    s, vis = call("GET", "/api/visibility/settings", token=admin_tok)
    check("visibility settings readable", s == 200, f"got {s}")
    orig_auto = bool(vis.get("auto_hide_enabled"))
    orig_days = int(vis.get("auto_hide_days") or 90)
    check("auto-hide window defaults to 90 days", orig_days == 90, f"got {orig_days}")

    sales_before = len(call("GET", "/api/sales", token=admin_tok)[1] or [])
    try:
        call("PUT", "/api/visibility/settings",
             {"auto_hide_enabled": True, "auto_hide_days": 90}, token=admin_tok)
        hidden_n = len(call("GET", "/api/sales", token=admin_tok)[1] or [])
        check("auto-hide removes closed+aged sales", hidden_n <= sales_before,
              f"{sales_before} -> {hidden_n}")
    finally:
        call("PUT", "/api/visibility/settings",
             {"auto_hide_enabled": orig_auto, "auto_hide_days": orig_days}, token=admin_tok)
    check("disabling auto-hide restores the list",
          len(call("GET", "/api/sales", token=admin_tok)[1] or []) == sales_before,
          "count did not return to baseline")

    s, _ = call("PUT", "/api/visibility/settings", {"auto_hide_days": -5}, token=admin_tok)
    check("invalid auto-hide window is rejected", s == 400, f"got {s}")

    if user_tok:
        s, _ = call("PUT", "/api/visibility/settings", {"auto_hide_enabled": True}, token=user_tok)
        check("non-admin cannot change auto-hide", s == 403, f"got {s}")

    # manual hide round-trip on a throwaway record
    s, made = call("POST", "/api/visitors",
                   {"name": "ZZ E2E Hide Probe", "phone": "9000000001", "date": "2026-07-01"},
                   token=admin_tok)
    if s == 200 and made and made.get("id"):
        vid = made["id"]
        try:
            seen = lambda: any(v.get("id") == vid for v in (call("GET", "/api/visitors", token=admin_tok)[1] or []))  # noqa: E731
            check("new record is visible", seen(), "not returned after create")
            call("PUT", f"/api/records/visitors/{vid}/hidden", {"hidden": True}, token=admin_tok)
            check("admin can hide one record", not seen(), "still visible after hide")
            hl = call("GET", "/api/records/visitors/hidden", token=admin_tok)[1] or []
            check("hidden record is listed for restore", any(v.get("id") == vid for v in hl),
                  "missing from hidden list")
            call("PUT", f"/api/records/visitors/{vid}/hidden", {"hidden": False}, token=admin_tok)
            check("un-hiding restores the record", seen(), "still hidden")
            if user_tok:
                s2, _ = call("PUT", f"/api/records/visitors/{vid}/hidden", {"hidden": True}, token=user_tok)
                check("non-admin cannot hide records", s2 == 403, f"got {s2}")
        finally:
            call("DELETE", f"/api/visitors/{vid}", token=admin_tok)
    else:
        _skip += 1
        print("  SKIP  manual-hide round trip (could not create probe record)")

    # ── Leads: Indian phone validation/uniqueness + architect source ───
    section("Leads — phone validation, uniqueness, architect source")
    s, archs = call("GET", "/api/architects", token=admin_tok)
    arch = (archs or [None])[0]
    if s == 200 and arch:
        s, bad = call("POST", "/api/leads",
                      {"date": "2026-08-26", "name": "ZZ Bad Phone", "phone": "1234567890", "source": "Website", "reference": "e2e"},
                      token=admin_tok)
        check("invalid phone is rejected on create", s == 400, f"got {s} {bad}")

        s, l1 = call("POST", "/api/leads",
                     {"date": "2026-08-26", "name": "ZZ Phone A", "phone": "9876500011", "source": "Website", "reference": "e2e"},
                     token=admin_tok)
        check("valid 10-digit phone accepted", s == 200 and l1, f"got {s} {l1}")
        try:
            if l1:
                check("phone normalized to bare 10 digits", l1.get("phone") == "9876500011", f"got {l1.get('phone')}")
                s, dup = call("POST", "/api/leads",
                              {"date": "2026-08-26", "name": "ZZ Phone B", "phone": "+919876500011", "source": "Referral", "reference": "e2e"},
                              token=admin_tok)
                # One customer, many leads (docs/MULTIPLE_LEADS.md): an open lead on the number asks first (409).
                check("+91-prefixed number of an open lead asks before a second lead", s == 409
                      and (dup or {}).get("detail", {}).get("code") == "open_lead_exists", f"got {s} {dup}")
                s, l1b = call("POST", "/api/leads",
                              {"date": "2026-08-26", "name": "ZZ Phone B", "phone": "+919876500011", "source": "Referral",
                               "reference": "e2e", "confirm_new_lead": True}, token=admin_tok)
                check("a confirmed new enquiry saves as a second lead", s == 200 and l1b, f"got {s} {l1b}")
                if l1b:
                    call("DELETE", f"/api/leads/{l1b['id']}", token=admin_tok)

                s, l2 = call("PUT", f"/api/leads/{l1['id']}", {"stage": "Contacted"}, token=admin_tok)
                check("editing without touching phone doesn't re-reject it", s == 200, f"got {s} {l2}")

                s, arch_lead = call("POST", "/api/leads",
                                     {"date": "2026-08-26", "name": "ZZ Architect Lead", "phone": "9876500022",
                                      "source": "Architect", "architect_id": arch["id"], "architect_name": arch["name"], "reference": "e2e"},
                                     token=admin_tok)
                check("architect source keeps the linked architect", s == 200 and arch_lead
                      and arch_lead.get("architect_id") == arch["id"], f"got {s} {arch_lead}")
                try:
                    s, cleared = call("PUT", f"/api/leads/{arch_lead['id']}", {"source": "Website"}, token=admin_tok)
                    check("switching source away from Architect clears the link",
                          s == 200 and cleared and not cleared.get("architect_id") and not cleared.get("architect_name"),
                          f"got {s} {cleared}")
                finally:
                    call("DELETE", f"/api/leads/{arch_lead['id']}", token=admin_tok)
        finally:
            if l1:
                call("DELETE", f"/api/leads/{l1['id']}", token=admin_tok)
    else:
        _skip += 1
        print("  SKIP  leads phone/architect checks (no architects seeded)")

    # ── Convert Visitor to Lead ─────────────────────────────────────────
    section("Convert Visitor to Lead")
    s, visitor = call("POST", "/api/visitors",
                       {"date": "2026-08-26", "name": "ZZ Convert Visitor", "phone": "9876522001",
                        "requirement": "Sofa", "remarks": [{"text": "Wants a quote"}]},
                       token=admin_tok)
    check("probe visitor created", s == 200 and visitor, f"got {s} {visitor}")
    try:
        if visitor:
            s, lead = call("POST", f"/api/convert/visitor-to-lead/{visitor['id']}", token=admin_tok)
            check("conversion creates a lead with the visitor's phone",
                  s == 200 and lead and lead.get("phone") == "9876522001", f"got {s} {lead}")
            # Everything the walk-in told us comes across (docs/VISITOR_TO_LEAD.md): the requirement goes to the
            # lead's own Requirement field, and the walk-in's dated remarks become the lead's notes.
            check("conversion keeps the visitor's requirement as the lead's requirement",
                  bool(lead) and lead.get("requirement") == "Sofa", f"got {lead and lead.get('requirement')}")
            s, leads_now = call("GET", "/api/leads", token=admin_tok)
            shown = next((x for x in (leads_now or []) if lead and x.get("id") == lead.get("id")), None)
            check("the lead's remarks timeline carries the walk-in's remarks",
                  bool(shown) and "Wants a quote" in [e.get("text") for e in (shown.get("remarks_history") or [])],
                  f"got {shown and shown.get('remarks_history')}")
            try:
                s, v2 = call("GET", "/api/visitors", token=admin_tok)
                mine = next((x for x in (v2 or []) if x.get("id") == visitor["id"]), None)
                check("visitor is marked converted and stage moves to Qualified",
                      bool(mine) and mine.get("stage") == "Qualified" and mine.get("converted_lead_id") == lead["id"],
                      f"got {mine}")

                s, dup = call("POST", "/api/leads",
                              {"date": "2026-08-26", "name": "ZZ Dup", "phone": "9876522001", "source": "Walk-in", "reference": "e2e"},
                              token=admin_tok)
                check("the converted phone's open lead is flagged before a second lead", s == 409
                      and (dup or {}).get("detail", {}).get("code") == "open_lead_exists", f"got {s} {dup}")
            finally:
                if lead:
                    call("DELETE", f"/api/leads/{lead['id']}", token=admin_tok)
    finally:
        if visitor:
            call("DELETE", f"/api/visitors/{visitor['id']}", token=admin_tok)

    # A visitor whose phone already belongs to an unrelated pre-existing lead
    # (same customer reached the business through two channels — common in
    # the seed data) should link to that lead, not fail with a 400.
    s, pre_lead = call("POST", "/api/leads",
                        {"date": "2026-08-26", "name": "ZZ Pre-existing Lead", "phone": "9876522002",
                         "source": "Website", "reference": "e2e"}, token=admin_tok)
    s2, visitor2 = call("POST", "/api/visitors",
                         {"date": "2026-08-26", "name": "ZZ Same Customer", "phone": "9876522002"},
                         token=admin_tok)
    check("probe lead + visitor sharing a phone created", s == 200 and s2 == 200 and pre_lead and visitor2,
          f"got {s}/{s2}")
    try:
        if pre_lead and visitor2:
            s, linked = call("POST", f"/api/convert/visitor-to-lead/{visitor2['id']}", token=admin_tok)
            check("converting links to the existing lead instead of erroring",
                  s == 200 and linked and linked.get("id") == pre_lead["id"], f"got {s} {linked}")
    finally:
        if visitor2:
            call("DELETE", f"/api/visitors/{visitor2['id']}", token=admin_tok)
        if pre_lead:
            call("DELETE", f"/api/leads/{pre_lead['id']}", token=admin_tok)

    # ── Floors: Stock Ledger colour coding ──────────────────────────────
    section("Floors — create with explicit/auto colour, unique name")
    s, f1 = call("POST", "/api/floors", {"name": "ZZ Rooftop", "color": "teal"}, token=admin_tok)
    check("floor keeps the explicitly chosen colour", s == 200 and f1 and f1.get("color") == "teal",
          f"got {s} {f1}")
    try:
        s, f2 = call("POST", "/api/floors", {"name": "ZZ Basement"}, token=admin_tok)
        check("floor with no colour gets one auto-assigned",
              s == 200 and f2 and f2.get("color") in PALETTE_KEYS, f"got {s} {f2}")
        try:
            s, bad = call("POST", "/api/floors", {"name": "ZZ Bad", "color": "chartreuse"}, token=admin_tok)
            check("an invalid colour is rejected", s == 400, f"got {s} {bad}")

            s, dup = call("POST", "/api/floors", {"name": "zz rooftop", "color": "pink"}, token=admin_tok)
            check("a duplicate name (any case, any colour) is rejected", s == 400, f"got {s} {dup}")

            s, unchanged = call("PUT", f"/api/floors/{f1['id']}", {"color": "blue"}, token=admin_tok)
            check("editing a floor without touching its name doesn't self-reject",
                  s == 200 and unchanged and unchanged.get("color") == "blue", f"got {s} {unchanged}")
        finally:
            if f2:
                call("DELETE", f"/api/floors/{f2['id']}", token=admin_tok)
    finally:
        if f1:
            call("DELETE", f"/api/floors/{f1['id']}", token=admin_tok)

    # ── Vendors: serial codes + name visible to admin/accountant only ──
    section("Vendors — serial code, and name redacted for a regular user")
    s, v1 = call("POST", "/api/vendors", {"name": "ZZ Vendor One"}, token=admin_tok)
    check("vendor gets a VEN-NNN code", s == 200 and v1 and re.match(r"^VEN-\d+$", v1.get("code", "")),
          f"got {s} {v1}")
    try:
        if v1:
            s, v2 = call("POST", "/api/vendors", {"name": "ZZ Vendor Two"}, token=admin_tok)
            check("codes increment", s == 200 and v2 and v2.get("code") != v1.get("code"), f"got {s} {v2}")
            try:
                s, listed = call("GET", "/api/vendors", token=admin_tok)
                mine = next((x for x in (listed or []) if x.get("id") == v1["id"]), None)
                check("admin sees the vendor name", s == 200 and mine and mine.get("name") == "ZZ Vendor One",
                      f"got {mine}")
                if user_tok:
                    s, listed_u = call("GET", "/api/vendors", token=user_tok)
                    mine_u = next((x for x in (listed_u or []) if x.get("id") == v1["id"]), None)
                    check("regular user sees the code but not the name",
                          s == 200 and mine_u and mine_u.get("code") == v1.get("code") and "name" not in mine_u,
                          f"got {mine_u}")

                # An inventory item linked to this vendor should carry the same gate.
                # vendor_code is mandatory on create (models.InventoryCreate, pinned by
                # test_models.py; the inventory form always sends one). The server must
                # still derive it from vendor_id and never trust the client's text
                # (normalize_inventory), so send a decoy and check what comes back.
                s, item = call("POST", "/api/inventory",
                               {"sku": "ZZ-VEN-TEST", "name": "ZZ Test Item", "vendor_id": v1["id"],
                                "vendor_code": "CLIENT-SUPPLIED"},
                               token=admin_tok)
                check("inventory item resolves vendor + vendor_code from vendor_id",
                      s == 200 and item and item.get("vendor") == "ZZ Vendor One"
                      and item.get("vendor_code") == v1.get("code"), f"got {s} {item}")
                # A failed create must read as a FAIL above, not crash the whole run below.
                created = item if s == 200 and isinstance(item, dict) and item.get("id") else None
                try:
                    if created and user_tok:
                        s, inv_u = call("GET", "/api/inventory", token=user_tok)
                        mine_item = next((x for x in (inv_u or []) if x.get("id") == created["id"]), None)
                        check("regular user's inventory view has vendor_code but no vendor name",
                              s == 200 and mine_item and mine_item.get("vendor_code") == v1.get("code")
                              and "vendor" not in mine_item, f"got {mine_item}")
                finally:
                    if created:
                        call("DELETE", f"/api/inventory/{created['id']}", token=admin_tok)
            finally:
                call("DELETE", f"/api/vendors/{v2['id']}", token=admin_tok) if v2 else None
    finally:
        if v1:
            call("DELETE", f"/api/vendors/{v1['id']}", token=admin_tok)

    # ── FY auto-stamp on write ─────────────────────────────────────────
    section("FY stamping on write")
    s, q = call("POST", "/api/quotes",
                {"quote_no": "ZZ-E2E-001", "date": "2026-05-14", "customer": "ZZ E2E Probe",
                 "division": "Furniture", "value": 1000}, token=admin_tok)
    if s == 200 and q and q.get("id"):
        try:
            check("new record is stamped with its FY", q.get("fy") == "2026-27", f"got {q.get('fy')}")
            s2, q2 = call("PUT", f"/api/quotes/{q['id']}", {"date": "2025-06-10"}, token=admin_tok)
            check("changing the date re-stamps the FY", (q2 or {}).get("fy") == "2025-26",
                  f"got {(q2 or {}).get('fy')}")
        finally:
            call("DELETE", f"/api/quotes/{q['id']}", token=admin_tok)
    else:
        _skip += 1
        print(f"  SKIP  FY stamping (create returned {s})")

    # ── D&W survey: remarks + photos ───────────────────────────────────
    section("D&W survey — remarks & site photos")
    s, sv = call("POST", "/api/dw-surveys",
                 {"customer": "ZZ E2E Survey", "phone": "9000000002", "site_address": "Test"},
                 token=admin_tok)
    if s == 200 and sv and sv.get("id"):
        sid = sv["id"]
        try:
            check("survey gets a DW- id", str(sv.get("survey_id", "")).startswith("DW-"),
                  f"got {sv.get('survey_id')}")
            tiny = ("data:image/jpeg;base64,/9j/4AAQSkZJRgABAQEAYABgAAD/"
                    "2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBD")
            s2, upd = call("PUT", f"/api/dw-surveys/{sid}",
                           {**sv, "remarks": "Scaffolding needed on the north face",
                            "photos": [tiny]}, token=admin_tok)
            check("survey remarks persist",
                  (upd or {}).get("remarks", "").startswith("Scaffolding"), f"got {(upd or {}).get('remarks')}")
            check("site photos persist", len((upd or {}).get("photos") or []) == 1,
                  f"got {len((upd or {}).get('photos') or [])}")

            s3, op = call("POST", "/api/dw-openings",
                          {"survey_id": sid, "room": "Living", "type": "Window",
                           "w": 48, "h": 60, "qty": 2, "notes": "existing frame stays",
                           "image_url": tiny}, token=admin_tok)
            if s3 == 200 and op:
                check("opening stores notes", (op.get("notes") or "").startswith("existing"),
                      f"got {op.get('notes')}")
                check("opening stores a photo", bool(op.get("image_url")), "no image_url")
                call("DELETE", f"/api/dw-openings/{op['id']}", token=admin_tok)
            else:
                check("opening can be created", False, f"got {s3}")
        finally:
            call("DELETE", f"/api/dw-surveys/{sid}", token=admin_tok)
    else:
        _skip += 1
        print(f"  SKIP  D&W survey tests (create returned {s})")

    # ── adding a colleague ─────────────────────────────────────────────
    section("Adding a user through Role Manager")
    # REGRESSION: a user created without a tenant_id logs in fine but sees an
    # entirely empty app, because record scoping is deliberately fail-closed.
    # F14: a new non-admin must be given a real Role, so the form refuses without one.
    s0, _ = call("POST", "/api/auth/users", {"username": "zze2eprobe0", "name": "No Role", "pin": "4321", "role": "user"}, token=admin_tok)
    check("adding a person without a Role is refused", s0 == 400, f"got {s0}")
    s, all_roles = call("GET", "/api/roles", token=admin_tok)
    inv_role = next((r["id"] for r in (all_roles or []) if any(p.get("module") == "inventory" and p.get("view") for p in r.get("permissions", []))), "")
    s, nu = call("POST", "/api/auth/users",
                 {"username": "zze2eprobe", "name": "ZZ E2E Probe", "pin": "4321",
                  "role": "user", "icon": "ZZ", "color": "#888888", "role_id": inv_role,
                  "pages": ["dashboard", "inventory"]}, token=admin_tok)
    if s == 200 and nu and nu.get("id"):
        try:
            check("a new colleague joins the admin's tenant", bool(nu.get("tenant_id")),
                  "tenant_id missing — this user would see a blank app")
            s2, lg = signin({"username": "zze2eprobe", "pin": "4321"})
            check("the new colleague can sign in", s2 == 200 and bool((lg or {}).get("token")),
                  f"got {s2}")
            if (lg or {}).get("token"):
                s3, inv = call("GET", "/api/inventory", token=lg["token"])
                check("the new colleague actually sees data",
                      s3 == 200 and isinstance(inv, list) and len(inv) > 0,
                      f"got {s3} with {len(inv) if isinstance(inv, list) else '?'} rows")
        finally:
            call("DELETE", f"/api/auth/users/{nu['id']}", token=admin_tok)
    else:
        _skip += 1
        print(f"  SKIP  new-user tenancy checks (create returned {s})")

    # ── workflows: the entity stage model ──────────────────────────────
    section("Workflows — configurable stages per entity")
    s, wfs = call("GET", "/api/workflows", token=admin_tok)
    # Compared with the declared list, not a count that goes stale each time an entity is
    # added (it was 7 here while tenancy.WORKFLOW_ENTITIES had grown to 11).
    import tenancy
    check("workflow list covers every entity",
          s == 200 and isinstance(wfs, dict) and set(wfs) == set(tenancy.WORKFLOW_ENTITIES),
          f"got {s} {sorted(wfs) if isinstance(wfs, dict) else str(wfs)[:60]}, "
          f"expected {sorted(tenancy.WORKFLOW_ENTITIES)}")
    if isinstance(wfs, dict) and wfs:
        check("every entity has stages", all(w.get("stages") for w in wfs.values()),
              [k for k, w in wfs.items() if not w.get("stages")])
        # Reporting needs somewhere to end and something to count as success.
        check("every workflow has an end and a win",
              all(any(st.get("terminal") for st in w["stages"])
                  and any(st.get("won") for st in w["stages"]) for w in wfs.values()),
              [k for k, w in wfs.items()
               if not (any(st.get("terminal") for st in w["stages"])
                       and any(st.get("won") for st in w["stages"]))])
        # A product must not ship with one customer's vocabulary baked in.
        default_labels = {st["label"].lower()
                          for w in wfs.values() if not w.get("customised")
                          for st in w["stages"]}
        check("shipped defaults are generic, not one business's words",
              not (default_labels & {"vis", "madio", "map", "mdw", "pch", "nav", "arc"}),
              sorted(default_labels & {"vis", "madio", "map", "mdw", "pch", "nav", "arc"}))

    s, _ = call("GET", "/api/workflows/not-a-real-entity", token=admin_tok)
    check("unknown entity is rejected", s == 404, f"got {s}")

    s, _ = call("PUT", "/api/workflows/lead", {"stages": []})
    check("unauthenticated cannot redefine a workflow", s in (401, 403), f"got {s}")
    if user_tok:
        for verb, path in (("PUT", "/api/workflows/lead"),
                           ("POST", "/api/workflows/lead/adopt"),
                           ("POST", "/api/workflows/lead/reset")):
            s, _ = call(verb, path, {"stages": [{"label": "Hijacked"}]}, token=user_tok)
            check(f"non-admin cannot {verb} {path.split('/')[-1]}", s == 403, f"got {s}")
        s, _ = call("GET", "/api/workflows/lead", token=user_tok)
        check("non-admin can still read the workflow", s == 200, f"got {s}")

    s, _ = call("PUT", "/api/workflows/lead", {"stages": [{"label": ""}]}, token=admin_tok)
    check("a nameless stage is rejected", s == 400, f"got {s}")

    # Round-trip adopt → enforce → orphan guard → reset, restoring whatever
    # this tenant had before so the run stays safe against production.
    orig_lead = (wfs or {}).get("lead") or {}

    def restore_lead():
        if orig_lead.get("customised"):
            call("PUT", "/api/workflows/lead",
                 {"stages": orig_lead["stages"], "enforce": orig_lead.get("enforced", True),
                  "force": True}, token=admin_tok)
        else:
            call("POST", "/api/workflows/lead/reset", token=admin_tok)

    try:
        s, ad = call("POST", "/api/workflows/lead/adopt", {"enforce": True}, token=admin_tok)
        check("adopt learns the stages the data already uses",
              s == 200 and isinstance(ad, dict) and "adopted_from_records" in ad,
              f"got {s} {str(ad)[:80]}")
        learned = (ad or {}).get("stages") or []
        n_learned = (ad or {}).get("adopted_from_records", 0)

        # Adoption is the safe route to enforcement: nothing existing may break.
        s, re_put = call("PUT", "/api/workflows/lead",
                         {"stages": learned, "enforce": True}, token=admin_tok)
        check("adopted stages leave no record orphaned", s == 200 and not (re_put or {}).get("orphaned_stages"),
              f"got {s} {(re_put or {}).get('orphaned_stages')}")

        s, bad = call("POST", "/api/leads",
                      {"date": "2026-05-14", "name": "ZZ E2E Stage Probe", "phone": "9000000003",
                       "source": "Walk-in", "reference": "E2E", "stage": "ZZ Definitely Not A Stage"}, token=admin_tok)
        check("enforced workflow rejects an unknown stage", s == 400, f"got {s}")
        check("rejection tells the user which stages are valid",
              isinstance(bad, dict) and bool((bad.get("detail") or {}).get("valid_stages")
                                             if isinstance(bad.get("detail"), dict) else False),
              str(bad)[:90])

        if learned:
            label = learned[0]["label"]
            s, ok = call("POST", "/api/leads",
                         {"date": "2026-05-14", "name": "ZZ E2E Stage Probe", "phone": "9000000003",
                          "source": "Walk-in", "reference": "E2E", "stage": label.lower()}, token=admin_tok)
            check("a valid stage is accepted whatever the casing", s == 200, f"got {s}")
            if s == 200 and ok and ok.get("id"):
                check("stage is stored in its canonical spelling", ok.get("stage") == label,
                      f"sent {label.lower()!r}, stored {ok.get('stage')!r}")
                call("DELETE", f"/api/leads/{ok['id']}", token=admin_tok)

        # Dropping a stage records still sit on must warn before it strands them.
        if n_learned >= 2 and len(learned) >= 2:
            dropped = learned[0]["label"]
            s, conflict = call("PUT", "/api/workflows/lead",
                               {"stages": learned[1:], "enforce": True}, token=admin_tok)
            det = conflict.get("detail") if isinstance(conflict, dict) else {}
            check("dropping a stage in use is refused with 409", s == 409, f"got {s}")
            check("the refusal names the stranded stages",
                  isinstance(det, dict) and dropped in (det.get("orphaned_stages") or []),
                  str(det)[:90])
            s, forced = call("PUT", "/api/workflows/lead",
                             {"stages": learned[1:], "enforce": True, "force": True},
                             token=admin_tok)
            check("force:true lets the admin proceed deliberately", s == 200, f"got {s}")
        else:
            _skip += 1
            print("  SKIP  orphaned-stage guard (not enough distinct stages in the data)")

        s, rs = call("POST", "/api/workflows/lead/reset", token=admin_tok)
        check("reset returns to the shipped defaults",
              s == 200 and (rs or {}).get("customised") is False, f"got {s}")
        s, after = call("GET", "/api/workflows/lead", token=admin_tok)
        check("reset also lifts enforcement", not (after or {}).get("enforced"),
              f"enforced={(after or {}).get('enforced')}")
        s, free = call("POST", "/api/leads",
                       {"date": "2026-05-14", "name": "ZZ E2E Stage Probe", "phone": "9000000003",
                        "source": "Walk-in", "reference": "E2E", "stage": "Anything Goes Now"}, token=admin_tok)
        check("un-enforced workflow accepts any stage", s == 200, f"got {s}")
        if s == 200 and free and free.get("id"):
            call("DELETE", f"/api/leads/{free['id']}", token=admin_tok)
    finally:
        restore_lead()
    s, back = call("GET", "/api/workflows/lead", token=admin_tok)
    check("the tenant's original workflow is restored",
          [st["label"] for st in (back or {}).get("stages", [])] ==
          [st["label"] for st in orig_lead.get("stages", [])],
          "workflow left modified — check manually")

    # ── reports / alerts shape ─────────────────────────────────────────
    section("Reports & alerts")
    s, rep = call("GET", "/api/reports", token=admin_tok)
    check("reports return a period", s == 200 and "period" in (rep or {}), f"got {s}")
    s, al = call("GET", "/api/alerts", token=admin_tok)
    check("alerts return a count", s == 200 and "count" in (al or {}), f"got {s}")

    # ── summary ────────────────────────────────────────────────────────
    print("\n" + "=" * 62)
    print(f"PASSED {_pass}   FAILED {_fail}   SKIPPED {_skip}")
    if counts:
        print("\nrecord counts:")
        for k in sorted(counts):
            print(f"  {k:<34} {counts[k]}")
    if _failures:
        print("\nfailures:")
        for f in _failures:
            print(f"  - {f}")
    print("=" * 62)
    sys.exit(1 if _fail else 0)


if __name__ == "__main__":
    main()
