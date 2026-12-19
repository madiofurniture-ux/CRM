"""Every Mongo call on a tenant collection is tenant-scoped, or has been reviewed.

CLAUDE.md: every query goes through `tenancy.scope` (reads) and `tenancy.stamp`
(writes); no cross-tenant reads, ever. CI's grep only catches `db.x.find({})`. This
reads the backend's source (ast) and, for each `db.<tenant collection>.<operation>`,
asks whether the filter is provably scoped: a call to tenancy.scope / fy_query, a
dict that names tenant_id, or a variable that was assigned from one of those in the
same function (or returned by an `..._or_404` helper that hands back the scoped
filter). Anything else must be on the reviewed list below, with the reason it is
safe. A new unscoped query therefore fails this test until someone has looked at it.

The first run of this audit found `_handle_lead_followup_reminder` reading and writing
a lead by id alone; it is fixed (tests/test_agent_tasks.py) and no longer listed."""
import ast
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

import tenancy  # noqa: E402

TENANT = set(tenancy.TENANT_COLLECTIONS)
OPS = {"find", "find_one", "update_one", "update_many", "delete_one", "delete_many", "count_documents",
       "find_one_and_update", "find_one_and_delete", "find_one_and_replace", "replace_one", "distinct", "aggregate"}
SCOPERS = ("scope", "fy_query", "_scoped")      # a helper named *_scoped wraps a filter that is already scoped
SEEDING = {"seed.py"}        # first-run demo data for the default company: there is no caller to scope by

# (file, function, collection, operation) -> why it is safe. Reviewed by hand.
REVIEWED = {
    # Staff names cleanup undo: the backup rows of one run. The admin screen passes its own company as `only`
    # (tenant_id); the command-line tool is run by hand by the owner. Each restore writes by the row's tenant_id.
    ("staff_names_migration.py", "undo", "<dynamic>", "find"): "one run's backups, narrowed to the caller's company",
    # Start-up, no route: lists which companies have Roles, then reads and writes each company's own Roles by tenant_id.
    ("server.py", "grant_sales_manager_convert_quotes", "roles", "find"): "start-up job: tenant ids only, then per company",
    ("server.py", "grant_sales_walkin_edit", "roles", "find"): "start-up job: tenant ids only, then per company",
    ("server.py", "seed_partner_analytics_set", "roles", "find"): "start-up job: tenant ids only, then per company",
    ("server.py", "seed_landing_cash_set", "roles", "find"): "start-up job: tenant ids only, then per company",
    ("server.py", "contact_lookups_startup", "roles", "find"): "start-up job: tenant ids only, then per company",
    # Start-up retry of the "raise vendor POs" outbox (docs/HYBRID_FULFILMENT.md): one worker for every company; each
    # event is then processed as its own company's user (tenant_id from the event), every read and write scoped by it.
    ("server.py", "fulfilment_outbox_sweep", "fulfilment_outbox", "find"): "start-up job: then per company's event",
    # New-lead response check (docs/LEAD_RESPONSE.md): one background job for every company; lists which companies
    # have leads still waiting on a first contact, then reads and writes each company's leads as its own system user.
    ("server.py", "run_lead_response_checks", "leads", "distinct"): "background job: tenant ids only, then per company",
    ("server.py", "run_clearance_rebuilds", "clearance_combos", "distinct"): "background job: tenant ids only, then each company rebuilt as itself",
    ("server.py", "run_clearance_rebuilds", "settings", "find"): "scheduler: which companies switched the automatic clearance rebuild off; ids only",
    # The queue has one worker for every company by design; each claimed task carries its tenant_id and the
    # handlers scope by it (see _handle_lead_followup_reminder).
    ("agent_tasks.py", "schedule_task", "agent_tasks", "update_one"): "id of a row just read through a scoped query",
    ("agent_tasks.py", "_claim_by_id", "agent_tasks", "find_one_and_update"): "system worker, all companies",
    ("agent_tasks.py", "claim_batch", "agent_tasks", "find"): "system worker, all companies",
    ("agent_tasks.py", "complete_task", "agent_tasks", "update_one"): "system worker, id of a claimed task",
    ("agent_tasks.py", "reconcile", "agent_tasks", "update_many"): "system worker, all companies",
    # Not reachable from any route: callers pass the id of a conversation they just fetched through a scoped query.
    ("agent_bridge.py", "append_event", "agent_conversations", "update_one"): "id of a scoped lookup; no route calls it",
    ("agent_bridge.py", "ask_question", "agent_conversations", "update_one"): "id of a scoped lookup; no route calls it",
    ("agent_bridge.py", "answer_question", "agent_conversations", "update_one"): "id of a scoped lookup; no route calls it",
    ("agent_bridge.py", "close_conversation", "agent_conversations", "update_one"): "id of a scoped lookup; no route calls it",
    # Architect Studio: `query` is what _board_access returns, i.e. tenancy.scope(...) narrowed by the caller's Role scope.
    ("server.py", "_board_or_404", "moodboards", "find_one"): "query from _board_access: tenancy.scope + Role scope",
    ("server.py", "_mutate_board", "moodboards", "find_one"): "query from _board_access: tenancy.scope + Role scope",
    ("server.py", "_mutate_board", "moodboards", "update_one"): "query from _board_access, plus the revision guard",
    ("server.py", "delete_moodboard", "moodboards", "delete_one"): "query from _board_access: tenancy.scope + Role scope",
    ("server.py", "_claim_quote_slot", "moodboards", "update_one"): "query from _board_access (tenancy.scope + Role scope) plus the claim guard",
    ("server.py", "_active_quote", "moodboards", "update_one"): "query from _board_access (tenancy.scope + Role scope) plus the link guard",
    ("server.py", "request_quotation", "moodboards", "update_one"): "query from _board_access (tenancy.scope + Role scope) plus the claim token",
    # public_id (relations.assign_public_id) stands in for a customer's real database id in URLs; it is
    # deliberately checked for uniqueness across ALL tenants, not scoped to one, same as the id itself.
    ("relations.py", "_unique_public_id", "customers", "find_one"): "public_id is a global (cross-tenant) key by design, like id",
    # System jobs that walk every company on purpose.
    ("server.py", "_backfill_fy_collection", "<dynamic>", "find"): "start-up backfill across companies",
    ("server.py", "ensure_validators", "<dynamic>", "count_documents"):
        "start-up count only (no rows read): a validator covers the whole collection",
    ("server.py", "_backfill_fy_collection", "<dynamic>", "update_many"): "by the _ids of the rows just read",
    ("server.py", "run_scheduled_flows", "flows", "find"): "scheduler: every company's active flows, run per tenant",
    ("server.py", "run_scheduled_flows", "flow_runs", "find"): "scheduler: waiting runs, narrowed to a tenant when given",
    # `owned` is the scoped filter returned by the lookup that found the row.
    ("server.py", "_run_flow_step", "<dynamic>", "update_one"): "owned = scoped lookup",
    ("server.py", "_flow_move_stage", "<dynamic>", "update_one"): "owned = scoped lookup (passed in by the step runner)",
    ("server.py", "_run_rule", "<dynamic>", "update_one"): "owned = scoped lookup",
    ("server.py", "add_to_shortlist", "<dynamic>", "update_one"): "owned from _shortlist_record (scoped)",
    ("server.py", "remove_from_shortlist", "<dynamic>", "update_one"): "owned from _shortlist_record (scoped)",
    ("server.py", "_decide_money_request", "money_requests", "update_one"): "owned from _money_request_or_404",
    ("server.py", "transfer_money_request", "money_requests", "update_one"): "owned from _money_request_or_404",
    # Attendance rows are updated by _id of a document the same request fetched through a scoped query.
    ("server.py", "check_in", "attendance", "update_one"): "_id of a scoped lookup",
    ("server.py", "check_out", "attendance", "update_one"): "_id of a scoped lookup",
    ("server.py", "check_out", "attendance", "find_one"): "_id of a scoped lookup",
    ("server.py", "regularize_attendance", "attendance", "update_one"): "_id of a scoped lookup",
    ("server.py", "regularize_attendance", "attendance", "find_one"): "_id of a scoped lookup",
    ("server.py", "mark_attendance_absent", "attendance", "update_one"): "_id of a scoped lookup",
    ("server.py", "mark_attendance_absent", "attendance", "find_one"): "_id of a scoped lookup",
    # The credential is the secret: the company comes from the row it names, and every read after is scoped to it.
    ("server.py", "_tally_connector_from_key", "tally_connector_keys", "find_one"): "connector key hash names its company (ingest and the Tally outbox both authenticate here)",
    ("server.py", "_shared_catalogue", "catalogue_shares", "find_one"): "unguessable share token names its company",
    ("server.py", "public_delivery_challan", "delivery_challans", "find_one"): "unguessable share token names its company",
    ("server.py", "_shared_quote", "quote_shares", "find_one"): "unguessable share token names its company",
    # Architect portal (docs/STUDIO_PORTAL.md): the public link is the sign-in, so the token row names its company;
    # every later read and write goes through tenancy.scope with that row's tenant_id.
    ("server.py", "_portal_link", "studio_partner_links", "find_one"): "unguessable portal token names its company",
    ("server.py", "_portal_client", "studio_client_links", "find_one"): "unguessable portal token names its company",
    # Website enquiries (docs/WEB_ENQUIRIES.md): the form's private address is the sign-in; its key row names its company.
    ("server.py", "public_web_enquiry", "settings", "find_one"): "unguessable website-form key names its company",
    ("server.py", "_maybe_run_email_campaigns", "email_campaigns", "find"): "scheduler: every campaign found is then sent as its own tenant_id",
    # Brevo event webhook (docs/EMAIL_CAMPAIGNS.md): one Brevo account per server, so a Brevo campaign id belongs to one
    # company; the row found carries its tenant_id, and every write after it is scoped by that tenant_id.
    ("server.py", "email_brevo_events", "email_campaign_recipients", "find_one"): "Brevo campaign ids are unique to the server's one Brevo account; writes scoped by the row's tenant_id",
    ("server.py", "_maybe_run_wa_broadcasts", "whatsapp_broadcasts", "find"): "scheduler: every row found is then sent as its own tenant_id",
    ("server.py", "_feedback_by_token", "feedback_requests", "find_one"): "unguessable feedback token names its company",
    ("server.py", "run_payment_reminders", "settings", "find"): "scheduler: which companies switched automatic reminders on; each then runs inside its own tenant",
    # Meta's webhook is unauthenticated and company-agnostic: phone_number_id itself names the
    # company (one registered owner per number, enforced by its unique index), so this lookup is
    # exactly how the tenant for the rest of the delivery gets resolved — there is no tenant yet
    # to scope by. The duplicate-registration check is the same: it must see every tenant's rows,
    # not just the caller's, or two tenants could register the same WhatsApp number.
    ("server.py", "_whatsapp_tenant_for", "whatsapp_numbers", "find_one"): "phone_number_id names its company, same as the Tally connector key",
    ("server.py", "add_whatsapp_number", "whatsapp_numbers", "find_one"): "global uniqueness check: a number can be registered to only one company",
}


def _is_scope_call(node) -> bool:
    if isinstance(node, ast.Await):
        node = node.value
    if isinstance(node, ast.Call):
        f = node.func
        name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
        return any(name == s or name.endswith(s) for s in SCOPERS)
    return False


def _names_tenant(node) -> bool:
    return isinstance(node, ast.Dict) and any(
        isinstance(k, ast.Constant) and k.value == "tenant_id" for k in node.keys if k is not None)


def _target(call):
    f = call.func
    if isinstance(f, ast.Attribute) and f.attr in OPS:
        v = f.value
        if isinstance(v, ast.Attribute) and isinstance(v.value, ast.Name) and v.value.id in ("db", "_db"):
            return v.attr, f.attr
        if isinstance(v, ast.Subscript) and isinstance(v.value, ast.Name) and v.value.id in ("db", "_db"):
            return "<dynamic>", f.attr
    return None, None


def audit():
    """-> (calls examined, [(file, line, function, collection, operation, filter)] not provably scoped)"""
    examined, unscoped = 0, []
    for path in sorted(BACKEND.glob("*.py")):
        if path.name.startswith("test") or path.name in SEEDING:
            continue
        tree = ast.parse(path.read_text())
        for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
            scoped = set()
            for n in ast.walk(fn):
                if isinstance(n, ast.Assign):
                    if _is_scope_call(n.value) or _names_tenant(n.value):
                        scoped |= {t.id for t in n.targets if isinstance(t, ast.Name)}
                    elif isinstance(n.targets[0], ast.Tuple):
                        v = n.value.value if isinstance(n.value, ast.Await) else n.value
                        if isinstance(v, ast.Call) and "or_404" in ast.dump(v.func):
                            scoped |= {t.id for t in n.targets[0].elts if isinstance(t, ast.Name)}
            for n in ast.walk(fn):
                if not isinstance(n, ast.Call):
                    continue
                coll, op = _target(n)
                if not coll or (coll != "<dynamic>" and coll not in TENANT):
                    continue
                examined += 1
                arg = n.args[1] if op == "distinct" and len(n.args) > 1 else (n.args[0] if n.args else None)
                if op == "distinct" and len(n.args) < 2:
                    arg = None
                dumped = ast.dump(arg) if arg is not None else ""
                if op == "aggregate":
                    ok = "tenant_id" in dumped or "scope" in dumped
                else:
                    ok = arg is not None and (_is_scope_call(arg) or _names_tenant(arg) or "tenant_id" in dumped
                                              or "scope" in dumped or (isinstance(arg, ast.Name) and arg.id in scoped))
                if not ok:
                    unscoped.append((path.name, n.lineno, fn.name, coll, op, ast.unparse(arg)[:80] if arg is not None else ""))
    return examined, unscoped


def test_every_tenant_collection_query_is_scoped_or_reviewed():
    examined, unscoped = audit()
    assert examined > 600, f"the audit only saw {examined} calls: it is no longer reading the backend"
    new = [u for u in unscoped if (u[0], u[2], u[3], u[4]) not in REVIEWED]
    assert not new, (
        "These queries on tenant collections are not scoped by tenancy.scope / tenant_id. Scope them, or review them "
        "and add them to REVIEWED in tests/test_tenant_scope_audit.py with the reason they are safe:\n  "
        + "\n  ".join(f"{f}:{ln} in {fn}(): db.{c}.{op}({a})" for f, ln, fn, c, op, a in new))


def test_the_reviewed_list_has_no_stale_entries():
    _, unscoped = audit()
    seen = {(f, fn, c, op) for f, _ln, fn, c, op, _a in unscoped}
    stale = sorted(set(REVIEWED) - seen)
    assert not stale, f"reviewed entries that no longer match any call (remove them): {stale}"


def test_the_audit_catches_an_unscoped_call(tmp_path, monkeypatch):
    # prove the detector itself works: a handler reading by id alone is flagged, a scoped one is not
    sample = tmp_path / "sample.py"
    sample.write_text(
        "async def bad(db, i):\n    return await db.leads.find_one({'id': i})\n"
        "async def good(db, i, user):\n    return await db.leads.find_one(tenancy.scope({'id': i}, 'leads', user))\n"
        "async def good2(db, i, user):\n    owned = tenancy.scope({'id': i}, 'leads', user)\n    return await db.leads.find_one(owned)\n"
        "async def good3(db, i, tid):\n    return await db.leads.find_one({'id': i, 'tenant_id': tid})\n")
    monkeypatch.setattr(sys.modules[__name__], "BACKEND", tmp_path)
    examined, unscoped = audit()
    assert examined == 4
    assert [u[2] for u in unscoped] == ["bad"]
