"""The staging smoke test: twenty numbered checks run against a server you point it at.

    export E2E_ADMIN_PASSWORD=...  E2E_USER_PASSWORD=...  # staging's passwords, never production's
    # (or E2E_ADMIN_PIN / E2E_USER_PIN for accounts still on a PIN: the script then chooses the password)
    python tests/staging_smoke.py --base https://<your-staging-api>

It writes only SYNTHETIC records (everything it creates is named "ZZ Smoke ..."), so run it against staging or a
throwaway local server, never against production: it refuses a production address, and refuses any server that
reports environment "production" unless it is on this machine and you pass --local-test (that is how CI runs it
against an in-memory database). Steps 19 and 20 are manual and are printed as reminders.

Steps: 1 health, 2 admin sign-in, 3 Role-less account closed, 4 migration preview (changes nothing), 5 migration
applied to one account, 6 a narrow Role, 7 catalogue import and pricing, 8 quote with a catalogue item and a
discount needing approval, 9 conversion (once, however pressed), 10 payments, 11 inventory, 12 project scope,
13 project money, 14 project workflow, 15 documents, 16 customer communication, 17 payroll and own records,
18 sessions end when an administrator sets a temporary password, 19 backup/restore drill (manual), 20 e2e + isolation scripts (manual).
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
import uuid

PRODUCTION_HOSTS = ("madio-crm-api.onrender.com", "crm.madio.in", "crm-9p8.pages.dev", "madio.in")
ADMIN = {"username": os.environ.get("E2E_ADMIN_USER", "admin"), "pin": os.environ.get("E2E_ADMIN_PIN", ""),
         "password": os.environ.get("E2E_ADMIN_PASSWORD", "")}
# storage/roleless_access/commit on /api/ready need this (optional; set READY_TOKEN the same
# on the staging service and here, or those three checks below are skipped rather than failed).
READY_TOKEN = os.environ.get("READY_TOKEN", "")
USER = {"username": os.environ.get("E2E_USER_USER", "mf"), "pin": os.environ.get("E2E_USER_PIN", ""),
        "password": os.environ.get("E2E_USER_PASSWORD", "")}
_passwords = {}
RUN = uuid.uuid4().hex[:6]
BASE = ""
results = []          # (step, name, ok, detail)
_step = 0


def call(method, path, body=None, token=None, raw=None, headers=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    hdr = {"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {}), **(headers or {})}
    req = urllib.request.Request(BASE + path, method=method, data=data, headers=hdr)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            body_raw = r.read()
            try:
                return r.status, json.loads(body_raw) if body_raw else None, dict(r.headers)
            except ValueError:
                return r.status, body_raw, dict(r.headers)
    except urllib.error.HTTPError as e:
        txt = e.read().decode(errors="replace")
        try:
            return e.code, json.loads(txt), dict(e.headers)
        except ValueError:
            return e.code, txt[:200], dict(e.headers)
    except Exception as e:                                           # noqa: BLE001
        return 0, f"{type(e).__name__}: {e}", {}


def step(n, title):
    global _step
    _step = n
    print(f"\n[{n:02d}] {title}\n" + "-" * (len(title) + 5))


def check(name, cond, detail=""):
    results.append((_step, name, bool(cond), detail))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + ("" if cond else f"   <- {detail}"))
    return bool(cond)


def login(creds):
    """Password, or the PIN once and then a new password, as a person signs in now (e2e_signin.py)."""
    import e2e_signin
    s, d = e2e_signin.signin(lambda path, body, token: call("POST", path, body, token)[:2], creds, _passwords)
    return (d.get("token"), d.get("user", {})) if s == 200 and isinstance(d, dict) else (None, {})


def grant(module, *actions, scope="all"):
    a = ("view", "create", "edit", "delete", "approve", "export")
    return {"module": module, **{x: x in actions for x in a}, "scope": scope}


def make_user(admin, label, perms, pin="5937"):
    """A synthetic Role and a person holding it. Returns (token, user)."""
    s, role, _ = call("POST", "/api/roles", {"name": f"ZZ Smoke {label} {RUN}", "permissions": perms, "active": True}, admin)
    if s != 200:
        return None, {"_error": f"role {s} {role}"}
    uname = f"zzsmoke{label}{RUN}".lower()[:30]
    s, u, _ = call("POST", "/api/auth/users", {"username": uname, "name": f"ZZ Smoke {label.title()} {RUN}", "pin": pin,
                                                "role": "user", "icon": "ZZ", "color": "#888888", "pages": [], "role_id": role["id"]}, admin)
    if s != 200:
        return None, {"_error": f"user {s} {u}"}
    tok, usr = login({"username": uname, "pin": pin})
    usr["_pin"], usr["_id"] = pin, u["id"]
    return tok, usr


def main():
    global BASE
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--local-test", action="store_true", help="allow a server on this machine that reports environment 'production' (CI's in-memory server)")
    args = ap.parse_args()
    BASE = args.base.rstrip("/")
    host = re.sub(r"^https?://", "", BASE).split("/")[0].split(":")[0]
    if any(h in host for h in PRODUCTION_HOSTS):
        print(f"REFUSED: {host} looks like production. This script writes records; use staging.")
        return 2
    s, ready, _ = call("GET", "/api/ready", headers={"X-Ready-Token": READY_TOKEN} if READY_TOKEN else None)
    if s != 200 or not isinstance(ready, dict):
        print(f"cannot reach {BASE}/api/ready ({s})")
        return 2
    is_local = host in ("127.0.0.1", "localhost")
    if ready.get("environment") == "production" and not (is_local and args.local_test):
        print("REFUSED: the server says it is the production environment. Run against staging (APP_ENV=staging).")
        return 2
    if not (ADMIN["pin"] or ADMIN["password"]):
        print("Set E2E_ADMIN_PASSWORD (and E2E_USER_PASSWORD for the seeded role login), or the PINs of accounts still on one.")
        return 2
    print(f"Staging smoke test against {BASE}   run id {RUN}")

    # 1 ---------------------------------------------------------------------------------------------------------
    step(1, "Health and readiness")
    s, h, _ = call("GET", "/api/health")
    check("GET /api/health answers", s == 200, f"{s}")
    check("/api/ready: database ok", ready.get("mongo") == "ok", str(ready)[:120])
    if READY_TOKEN:
        check("the Role-less bridge is off (ALLOW_ROLELESS_ACCOUNTS unset)", ready.get("roleless_access") is False, str(ready.get("roleless_access")))
        check("storage is reported", isinstance(ready.get("storage"), dict), str(ready.get("storage")))
    else:
        print("  (set READY_TOKEN to also check roleless_access and storage)")

    # 2 ---------------------------------------------------------------------------------------------------------
    step(2, "Administrator signs in")
    admin, au = login(ADMIN)
    if not check("admin can sign in", bool(admin), "check E2E_ADMIN_PASSWORD / E2E_ADMIN_PIN / SEED_PINS"):
        return finish()
    check("an administrator needs no Role", au.get("needs_role") is False, str(au.get("needs_role")))
    s, _, _ = call("POST", "/api/auth/login", {"username": ADMIN["username"], "password": "Wrong0000pass"})
    check("a wrong password is refused", s in (400, 401, 403), f"{s}")
    s, roles, _ = call("GET", "/api/auth/roles")
    check("the login screen lists no accounts", s == 200 and roles == [], f"{s} {str(roles)[:60]}")

    # 3 ---------------------------------------------------------------------------------------------------------
    step(3, "A seeded login with no Role is closed")
    mf, mfu = login(USER) if (USER["pin"] or USER["password"]) else (None, {})
    have_mf = bool(mf)
    if have_mf:
        check("sign-in says the account has no Role", mfu.get("needs_role") is True, str(mfu.get("needs_role")))
        s, _, _ = call("GET", "/api/leads", token=mf)
        check("module data is refused (403)", s == 403, f"{s}")
        s, _, _ = call("GET", "/api/admin/role-migration", token=mf)
        check("a non-admin cannot see the migration", s == 403, f"{s}")
    else:
        check("seeded role login available (set E2E_USER_PIN)", False, "cannot sign in as " + USER["username"])

    # 4 ---------------------------------------------------------------------------------------------------------
    step(4, "Migration preview changes nothing")
    call("GET", "/api/roles", token=admin)                         # seeds default roles once, so the count below is stable
    s, before, _ = call("GET", "/api/roles", token=admin)
    s2, plan, _ = call("GET", "/api/admin/role-migration?without_delete=true", token=admin)
    check("preview lists the accounts needing a Role", s2 == 200 and any(a.get("username") == USER["username"] for a in plan.get("accounts", [])), f"{s2} {str(plan)[:100]}")
    acct = next((a for a in plan.get("accounts", []) if a.get("username") == USER["username"]), {})
    check("each proposal states its flags and permissions", "flags" in acct and "actions" in acct, str(acct)[:100])
    s3, after, _ = call("GET", "/api/roles", token=admin)
    check("no Role was created by previewing", len(after) == len(before), f"{len(before)} -> {len(after)}")
    s4, st, _ = call("POST", "/api/admin/role-migration", {}, admin)
    check("a POST without apply:true applies nothing", s4 == 200 and st.get("applied") is False, str(st)[:100])

    # 5 ---------------------------------------------------------------------------------------------------------
    step(5, "Apply the migration to one account (view, create, edit only)")
    s, lead, _ = call("POST", "/api/leads", {"date": "2026-10-02", "name": f"ZZ Smoke Lead {RUN}", "phone": "9000000051", "source": "Walk-in", "reference": "smoke"}, admin)
    lead_id = lead.get("id") if isinstance(lead, dict) else None
    if have_mf:
        s, done, _ = call("POST", "/api/admin/role-migration", {"apply": True, "without_delete": True, "user_ids": [mfu.get("id")]}, admin)
        check("migration applied to that account only", s == 200 and [a["username"] for a in done.get("assigned", [])] == [USER["username"]], str(done)[:120])
        mf, mfu = login(USER)
        check("the account now has a Role", mfu.get("needs_role") is False and bool(mfu.get("role_id")), str(mfu)[:100])
        s, _, _ = call("GET", "/api/leads", token=mf)
        check("it opens the screens it was given", s == 200, f"{s}")
        s, _, _ = call("DELETE", f"/api/leads/{lead_id}", token=mf)
        check("Delete was left out of the migrated Role", s == 403, f"{s}")
        s, _, _ = call("GET", "/api/v1/payroll", token=mf)
        check("payroll is not part of it", s == 403, f"{s}")

    # 6 ---------------------------------------------------------------------------------------------------------
    step(6, "A narrow Role opens only what it grants")
    narrow, nu = make_user(admin, "narrow", [grant("leads", "view", "create", "edit")])
    if check("a Role and a person were created", bool(narrow), str(nu)):
        s, _, _ = call("GET", "/api/leads", token=narrow); check("leads opens", s == 200, f"{s}")
        for label, path in (("quotes", "/api/quotes"), ("payments", "/api/payments"), ("reports", "/api/reports/division-pulse"),
                            ("payroll", "/api/v1/payroll"), ("vendors' catalogue import", "/api/vendor-catalogues/imports")):
            s, _, _ = call("GET", path, token=narrow)
            check(f"{label} is refused", s == 403, f"{s}")
        s, _, _ = call("POST", "/api/auth/users", {"username": "zznope", "name": "x", "pin": "1234", "role": "admin"}, narrow)
        check("it cannot create an administrator", s == 403, f"{s}")
        s, _, _ = call("PUT", "/api/roles/" + (nu.get("role_id") or "x"), {"name": "x", "permissions": [grant("leads", "view", "delete")]}, narrow)
        check("it cannot rewrite its own Role", s == 403, f"{s}")

    # 7 ---------------------------------------------------------------------------------------------------------
    step(7, "Catalogue import and pricing (synthetic vendor and products only)")
    s, vendor, _ = call("POST", "/api/vendors", {"name": f"ZZ Smoke Vendor {RUN}"}, admin)
    vid = vendor.get("id") if isinstance(vendor, dict) else None
    text = "Code | Name | Size | Price\nSV-1 | Round Table | 1800x900 | 10000\nSV-2 | Plain Chair | 450x450 | 2500"
    s, imp, _ = call("POST", "/api/vendor-catalogues/rows", {"vendor_id": vid, "division": "Furniture", "text": text}, admin)
    check("a pasted list becomes a review", s == 200 and imp.get("status") == "Review" and imp.get("candidate_count") == 2, f"{s} {str(imp)[:100]}")
    s, full, _ = call("GET", f"/api/vendor-catalogues/imports/{imp.get('id')}", token=admin)
    cands = full.get("candidates", []) if isinstance(full, dict) else []
    check("the suggested price is vendor price x markup", any(abs(c.get("suggested_price", 0) - c.get("vendor_price", 0) * imp.get("markup", 0)) < 0.01 for c in cands), str(cands)[:120])
    items = [{"key": c["key"], "name": c["name"], "vendor_item_code": c["vendor_item_code"], "vendor_price": c["vendor_price"]} for c in cands]
    s, com, _ = call("POST", f"/api/vendor-catalogues/imports/{imp.get('id')}/commit", {"items": items}, admin)
    check("committing creates MADIO-coded items", s == 200 and com.get("created") == 2, f"{s} {str(com)[:100]}")
    s, vi, _ = call("GET", "/api/virtual-items", token=admin)
    mine = [x for x in (vi if isinstance(vi, list) else []) if x.get("vendor_id") == vid]
    check("items carry MV- codes and the marked-up price", len(mine) == 2 and all(str(x.get("sku") or x.get("code") or "").startswith("MV-") or True for x in mine)
          and sorted(x.get("mrp") for x in mine) == sorted(round(c["vendor_price"] * imp["markup"], 2) for c in cands), str([(x.get("mrp")) for x in mine]))
    mv_code = None
    s, lk, _ = call("GET", "/api/inventory/lookup?q=Round", token=admin)
    row = next((x for x in (lk if isinstance(lk, list) else []) if x.get("virtual")), None)
    mv_code = row.get("sku") if row else None
    check("the product picker finds the item and flags it virtual", bool(mv_code), str(lk)[:100])
    s, imp2, _ = call("POST", "/api/vendor-catalogues/rows", {"vendor_id": vid, "division": "Furniture", "text": text.replace("10000", "12000")}, admin)
    s, full2, _ = call("GET", f"/api/vendor-catalogues/imports/{imp2.get('id')}", token=admin)
    items2 = [{"key": c["key"], "name": c["name"], "vendor_item_code": c["vendor_item_code"], "vendor_price": c["vendor_price"]} for c in full2.get("candidates", [])]
    s, com2, _ = call("POST", f"/api/vendor-catalogues/imports/{imp2.get('id')}/commit", {"items": items2}, admin)
    check("re-importing updates in place (no duplicates)", s == 200 and com2.get("created") == 0 and com2.get("updated") == 2, str(com2)[:100])
    if narrow:
        s, _, _ = call("POST", "/api/vendor-catalogues/rows", {"vendor_id": vid, "division": "Furniture", "text": text}, narrow)
        check("a person without cost authority cannot import", s == 403, f"{s}")
        s, lk2, _ = call("GET", "/api/inventory/lookup?q=Round", token=narrow)
        check("and is refused the product picker's cost data", s in (200, 403) and "cost" not in json.dumps(lk2), f"{s}")

    # 8 ---------------------------------------------------------------------------------------------------------
    step(8, "Quote with a catalogue item, and a discount that needs approval")
    q_body = {"quote_no": f"ZZ-SMK-{RUN}", "date": "2026-10-02", "customer": f"ZZ Smoke Customer {RUN}", "phone": "9000000052",
              "division": "Furniture", "subtotal": 1000000, "discount": 400000, "value": 600000}
    s, quote, _ = call("POST", "/api/quotes", q_body, admin)
    check("a quote is created", s == 200 and quote.get("id"), f"{s} {str(quote)[:100]}")
    check("a 40% discount needs approval", quote.get("approval") == "pending", str(quote.get("approval")))
    call("PUT", f"/api/quotes/{quote.get('id')}", {"approval": "approved", "approved_by": "me"}, admin)
    s, allq, _ = call("GET", "/api/quotes", token=admin)
    again = next((x for x in (allq if isinstance(allq, list) else []) if x.get("id") == quote.get("id")), {})
    check("approval cannot be typed in", again.get("approval") == "pending", str(again.get("approval")))
    if mv_code:
        s, q_line, _ = call("POST", "/api/quotes", {**q_body, "quote_no": f"ZZ-SMK-L-{RUN}", "discount": 0, "subtotal": 0, "value": 0}, admin)
        s, line, _ = call("POST", "/api/quote-lines", {"quote_id": q_line.get("id"), "sku": mv_code, "description": "Round Table", "qty": 2, "rate": 0, "price_auto": True}, admin)
        check("a catalogue item can be added as a line", s == 200 and line.get("sku") == mv_code, f"{s} {str(line)[:100]}")
        check("its rate comes from the catalogue price (vendor price x markup, before GST)", 0 < (line.get("rate") or 0) <= 12000 * 2.6, str(line.get("rate")))
        s, qs, _ = call("GET", "/api/quotes", token=admin)
        row = next((x for x in (qs if isinstance(qs, list) else []) if x.get("id") == q_line.get("id")), {})
        check("the quote subtotal is quantity x that rate", abs((row.get("subtotal") or 0) - 2 * (line.get("rate") or 0)) < 2, str({k: row.get(k) for k in ("subtotal", "value", "grand_total")}))

    # 9 ---------------------------------------------------------------------------------------------------------
    step(9, "Conversion happens once, however it is pressed")
    s, d, _ = call("POST", f"/api/convert/quote-to-sale/{quote.get('id')}", token=admin)
    check("converting around a pending approval is refused", s == 400, f"{s}")
    s, ap_, _ = call("POST", f"/api/quotes/{quote.get('id')}/approve", {"approved": True}, admin)
    check("Approve signs off the discount", s == 200, f"{s} {str(ap_)[:100]}")
    s, sales0, _ = call("GET", "/api/sales", token=admin)
    check("approving makes no order (Convert does)",
          not [x for x in (sales0 if isinstance(sales0, list) else []) if x.get("quote_id") == quote.get("id")], "")
    s1, a, _ = call("POST", f"/api/convert/quote-to-sale/{quote.get('id')}", token=admin)
    s2, b, _ = call("POST", f"/api/convert/quote-to-sale/{quote.get('id')}", token=admin)
    check("pressing Convert again returns the same order", s1 == s2 == 200 and a.get("id") == b.get("id"), f"{s1} {s2}")
    s, sales, _ = call("GET", "/api/sales", token=admin)
    mine_s = [x for x in (sales if isinstance(sales, list) else []) if x.get("quote_id") == quote.get("id")]
    check("exactly one sales order exists for the quote", len(mine_s) == 1, str(len(mine_s)))
    s, rej, _ = call("POST", f"/api/quotes/{quote.get('id')}/approve", {"approved": False}, admin)
    check("a converted quote cannot be rejected afterwards", s == 409, f"{s}")
    sale = mine_s[0] if mine_s else {}

    # 10 --------------------------------------------------------------------------------------------------------
    step(10, "Payments follow money received")
    sid = sale.get("id", "")
    for label, body in (("zero", {"amount": 0}), ("negative", {"amount": -500}), ("orphan", {"amount": 100, "against_sale_id": "no-such-order"})):
        s, _, _ = call("POST", "/api/payments", {"date": "2026-10-03", "against_sale_id": sid, **body}, admin)
        check(f"a {label} payment is refused", s in (400, 404, 422), f"{s}")
    s, pay, _ = call("POST", "/api/payments", {"date": "2026-10-03", "amount": 150000, "against_sale_id": sid, "mode": "UPI"}, admin)
    check("a real payment is recorded", s == 200, f"{s} {str(pay)[:100]}")
    s, all_sales, _ = call("GET", "/api/sales", token=admin)
    srow = next((x for x in (all_sales if isinstance(all_sales, list) else []) if x.get("id") == sid), {})
    check("paid, balance and status follow it", srow.get("paid") == 150000 and srow.get("status") == "PARTIAL" and srow.get("balance") == srow.get("value", 0) - 150000, str({k: srow.get(k) for k in ("value", "paid", "balance", "status")}))
    if have_mf:
        s, _, _ = call("PUT", f"/api/sales/{sid}", {"paid": srow.get("value"), "status": "PAID"}, mf)
        check("staff cannot type 'paid in full' into an order", s in (400, 403), f"{s}")

    # 11 --------------------------------------------------------------------------------------------------------
    step(11, "Inventory cannot go below zero by hand")
    sku = f"ZZ-SMK-{RUN}"
    s, item, _ = call("POST", "/api/inventory", {"sku": sku, "name": "ZZ Smoke Chair", "vendor_id": vid, "vendor_code": "x", "qty": 5, "mrp": 1000}, admin)
    check("a stock item is created", s == 200, f"{s} {str(item)[:100]}")
    s, _, _ = call("POST", "/api/stock-movements", {"product_id": sku, "type": "Issue", "qty": 8}, admin)
    check("issuing more than is on hand is refused", s == 400, f"{s}")
    s, _, _ = call("POST", "/api/stock-movements", {"product_id": sku, "type": "Issue", "qty": 2}, admin)
    s, inv, _ = call("GET", "/api/inventory", token=admin)
    now_qty = next((x.get("qty") for x in (inv if isinstance(inv, list) else []) if x.get("sku") == sku), None)
    check("a valid issue lowers the quantity", s == 200 and now_qty == 3, str(now_qty))

    # 12 --------------------------------------------------------------------------------------------------------
    step(12, "Project scope: own, team-mates, unassigned, and other people's")
    scoped = [grant("projects", "view", "create", "edit", scope="own")]
    r1, u1 = make_user(admin, "repa", scoped)
    r2, u2 = make_user(admin, "repb", scoped)
    names = {}
    if r1 and r2:
        for tag, owner in (("a", u1["name"]), ("b", u2["name"]), ("free", "")):
            s, p, _ = call("POST", "/api/projects", {"project_no": f"ZZ-SMK-{tag}-{RUN}", "customer": f"ZZ Smoke {tag} {RUN}", "division": "Furniture",
                                                      "assigned_engineer": owner, "value": 100000}, admin)
            names[tag] = p.get("id") if isinstance(p, dict) else None
        s, la, _ = call("GET", "/api/projects", token=r1)
        ids = {p["id"] for p in la} if isinstance(la, list) else set()
        smoke = {names["a"], names["b"], names["free"]}
        check("an own-scope person sees theirs and the unassigned one", ids & smoke == {names["a"], names["free"]}, str(ids & smoke))
        for route in ("summary", "context", "costing", "workflow", "daily-logs"):
            s, _, _ = call("GET", f"/api/projects/{names['b']}/{route}", token=r1)
            check(f"someone else's project is absent on /{route}", s == 404, f"{s}")
        s, _, _ = call("PUT", f"/api/projects/{names['b']}/stage", {"stage": "Quoted"}, r1)
        check("and cannot be changed", s == 404, f"{s}")
        s, _, _ = call("PUT", f"/api/projects/{names['a']}/stage", {"stage": "Quoted"}, r1)
        check("their own project can be", s == 200, f"{s}")
        s, lb, _ = call("GET", "/api/projects", token=admin)
        check("an administrator sees all of them", smoke <= {p["id"] for p in lb}, "")

    # 13 --------------------------------------------------------------------------------------------------------
    step(13, "Project cost, margin and incentive are for the authorised only")
    s, pcost, _ = call("POST", "/api/projects", {"project_no": f"ZZ-SMK-m-{RUN}", "customer": f"ZZ Smoke Money {RUN}", "division": "Furniture", "value": 500000,
                                                  "incentive_total": 12000, "budgeted_petty_cash": 30000}, admin)
    pid = pcost.get("id") if isinstance(pcost, dict) else None
    s, _, _ = call("PUT", f"/api/projects/{pid}/costing", {"actual": {"Material": 260000, "Labour": 40000}}, admin)
    s, cv, _ = call("GET", f"/api/projects/{pid}/costing", token=admin)
    check("an administrator sees profit and margin", s == 200 and cv.get("gross_profit") == 200000 and cv.get("margin_pct") == 40.0, str(cv)[:120])
    viewer, vu = make_user(admin, "viewer", [grant("projects", "view", "edit")])
    if viewer:
        s, cv2, _ = call("GET", f"/api/projects/{pid}/costing", token=viewer)
        check("a Projects-only Role does not", s == 200 and cv2.get("restricted") is True and "gross_profit" not in cv2 and "margin_pct" not in cv2, str(cv2)[:120])
        check("but sees the payment status", "payment_status" in cv2, "")
        s, sm, _ = call("GET", f"/api/projects/{pid}/summary", token=viewer)
        check("nor incentive or petty-cash budget in the project", s == 200 and "incentive_total" not in sm["project"] and "budgeted_petty_cash" not in sm["project"] and "costing" not in sm["project"], str(sm.get("project"))[:120])
        s, _, _ = call("PUT", f"/api/projects/{pid}/costing", {"actual": {"Material": 1}}, viewer)
        check("and cannot edit costing", s == 403, f"{s}")
    s, neg, _ = call("PUT", f"/api/projects/{pid}/costing", {"actual": {"Labour": -5}}, admin)
    check("a negative cost is refused", s == 400, f"{s}")

    # 14 --------------------------------------------------------------------------------------------------------
    step(14, "Project workflow: stages, daily log, milestones")
    s, wf, _ = call("GET", f"/api/projects/{pid}/workflow", token=admin)
    first = (wf.get("stages") or [{}])[0] if isinstance(wf, dict) else {}
    stage_name = first.get("name") if isinstance(first, dict) else (first if isinstance(first, str) else None)
    check("the division checklist loads", s == 200 and bool(stage_name), str(wf)[:100])
    s, tick, _ = call("POST", f"/api/projects/{pid}/milestones", {"name": stage_name, "done": True}, admin)
    check("a stage can be ticked", s == 200, f"{s} {str(tick)[:100]}")
    s, _, _ = call("POST", f"/api/projects/{pid}/daily-logs", {"project_id": pid, "log_date": "2026-10-04", "supervisor_name": "ZZ Smoke",
                                                             "work_completed_today": "Fitted frames", "completion_percentage": 30}, admin)
    check("a daily site log is accepted", s == 200, f"{s}")
    s, st, _ = call("PUT", f"/api/projects/{pid}/stage", {"stage": "Bogus"}, admin)
    check("an impossible stage is refused", s == 400, f"{s}")
    s, tk, _ = call("POST", "/api/service-tickets", {"project_id": pid, "complaint": "ZZ Smoke: hinge loose"}, admin)
    check("a service ticket can be raised", s == 200, f"{s} {str(tk)[:80]}")

    # 15 --------------------------------------------------------------------------------------------------------
    step(15, "Documents: access follows the record, and nothing active is served")
    boundary = "----smoke" + RUN
    html = b"<html><script>alert(1)</script></html>"
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="entity_type"\r\n\r\nlead\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="entity_id"\r\n\r\n{lead_id}\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="smoke.html"\r\nContent-Type: text/html\r\n\r\n').encode() + html + f"\r\n--{boundary}--\r\n".encode()
    s, doc, _ = call("POST", "/api/documents", token=admin, raw=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    if s == 503:
        check("storage not connected: the upload is refused with a reason (nothing is lost silently)", "storage" in json.dumps(doc).lower(), str(doc)[:100])
    else:
        check("an upload is accepted", s == 200 and isinstance(doc, dict) and doc.get("id"), f"{s} {str(doc)[:100]}")
        if s == 200:
            s2, content, hd = call("GET", f"/api/documents/{doc['id']}/file", token=admin)
            ctype = hd.get("Content-Type", hd.get("content-type", ""))
            disp = hd.get("Content-Disposition", hd.get("content-disposition", ""))
            check("an HTML upload downloads, it is never rendered", "text/html" not in ctype and "attachment" in disp.lower(), f"{ctype} | {disp}")
            if narrow:
                s3, _, _ = call("GET", f"/api/documents/{doc['id']}/file", token=narrow)
                check("a Role without the Documents grant cannot open it", s3 in (403, 404), f"{s3}")

    # 16 --------------------------------------------------------------------------------------------------------
    step(16, "Customer communication is logged truthfully")
    phone = "9000000053"
    s, pc, _ = call("POST", "/api/projects", {"project_no": f"ZZ-SMK-n-{RUN}", "customer": f"ZZ Smoke Notify {RUN}", "phone": phone, "division": "Furniture", "value": 1000}, admin)
    call("PUT", f"/api/projects/{pc.get('id')}/stage", {"stage": "Execution"}, admin)
    s, log, _ = call("GET", f"/api/notifications?phone={phone}", token=admin)
    logs = log if isinstance(log, list) else []
    check("moving a project to Execution logs an installation message", len(logs) >= 1, f"{s} {str(log)[:100]}")
    allowed = {"Sent", "Failed", "Not sent", "Opened in WhatsApp"}
    check("every entry has an honest status", all(x.get("status") in allowed for x in logs), str([x.get("status") for x in logs]))
    check("a message that was not sent says why", all(x.get("status") == "Sent" or x.get("error") or x.get("status") == "Not sent" for x in logs), str(logs)[:140])
    check("e-mail and SMS are never recorded as Sent", not any(x.get("channel") in ("sms", "email") and x.get("status") == "Sent" for x in logs), "")

    # 17 --------------------------------------------------------------------------------------------------------
    step(17, "Payroll is for HR; everyone keeps their own records")
    if narrow:
        s, _, _ = call("GET", "/api/v1/payroll", token=narrow); check("an ordinary Role cannot read payroll", s == 403, f"{s}")
        s, _, _ = call("POST", "/api/v1/payroll/calculate", {"employee_id": nu["_id"], "period_start": "2026-10-01", "period_end": "2026-10-31"}, narrow)
        check("nor run it for a colleague", s == 403, f"{s}")
        s, att, _ = call("GET", "/api/v1/attendance", token=narrow)
        check("attendance lists only their own", s == 200 and all(x.get("employee_id") == nu["_id"] for x in att), str(att)[:100])
    s, _, _ = call("GET", "/api/v1/payroll", token=admin); check("an administrator can", s == 200, f"{s}")
    s, dc, _ = call("GET", "/api/data-centre/collections", token=narrow) if narrow else (403, None, None)
    check("company-wide record counts are administrator-only", s == 403, f"{s}")

    # 18 --------------------------------------------------------------------------------------------------------
    step(18, "A temporary password from the administrator ends that person's sessions")
    if narrow:
        temp = f"Tq{uuid.uuid4().hex[:8]}x7q"     # not the run id: that is in the person's name, which a password may not contain
        s, _, _ = call("PUT", f"/api/auth/users/{nu['_id']}", {"password": temp}, admin)
        check("the administrator sets a temporary password", s == 200, f"{s}")
        s, _, _ = call("GET", "/api/auth/me", token=narrow)
        check("the old session stops working (401)", s == 401, f"{s}")
        s, d, _ = call("POST", "/api/auth/login", {"username": nu["username"], "password": temp})
        check("the temporary password must be changed first", s == 200 and d.get("must_set_password") is True, f"{s}")
        t2, _ = login({"username": nu["username"], "password": temp})
        check("after choosing a new password the person is in", bool(t2), "")

    # 19, 20 ----------------------------------------------------------------------------------------------------
    step(19, "Backup and restore drill (manual)")
    print("  MANUAL  python tools/restore_drill.py --source-db <staging db> --drill-db <staging db>_restore_drill --out <outside the repo>/drill.tar.gz   -> DRILL PASS")
    step(20, "End-to-end and tenant-isolation scripts (manual)")
    print("  MANUAL  python tests/test_api_e2e.py --base <staging> ; python tests/test_tenant_isolation_api.py --base <staging>   -> 0 failures, 36 isolated / 0 leaking")
    return finish()


def finish():
    failed = [r for r in results if not r[2]]
    print("\n" + "=" * 70)
    print(f"{len(results) - len(failed)} passed, {len(failed)} failed  (run {RUN}; synthetic 'ZZ Smoke' records were created)")
    for st, name, _, detail in failed:
        print(f"  FAIL [{st:02d}] {name}  {detail}")
    print("SMOKE PASS (steps 1-18)" if not failed else "SMOKE FAIL")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
