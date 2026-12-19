"""
Multi-tenancy and configurable entity workflows.

This is the foundation for running the CRM as a product for many businesses
instead of one. Two ideas, kept deliberately small:

1. TENANCY — every business record carries `tenant_id`. Reads are scoped to the
   signed-in user's tenant; writes are stamped with it. The tenant comes from
   the authenticated USER record, never from a header or a token claim the
   client could edit.

   Storage model: one database, `tenant_id` on every document. For this scale
   that beats a database per tenant — one connection pool, one migration, one
   backup — and the isolation guarantee lives in a single chokepoint below.

   FAIL CLOSED: if a caller has no tenant, queries match NOTHING rather than
   everything. A bug must lose data visibility, never leak another business's
   records.

2. WORKFLOWS — stages were hardcoded in five places in MADIO's own vocabulary
   ("Adv Received", "Site Not Ready"). A furniture retailer, a clinic and an
   agency need different words. Each tenant now owns a stage list per entity,
   stored as data and editable at runtime.
"""
from __future__ import annotations

import re
from typing import Any, Iterable

# Entities a tenant can define a workflow for. Adding one here is all it takes
# for the API and UI to expose it.
WORKFLOW_ENTITIES = ["visitor", "lead", "customer", "quote", "sale", "project",
                     "vendor_order", "purchase_order", "invoice", "product", "task",
                     "goods_receipt", "delivery_challan", "stock_count"]

# Which collection each entity's records live in.
ENTITY_COLLECTION = {
    "visitor": "visitors", "lead": "leads", "customer": "customers", "quote": "quotes",
    "sale": "sales", "project": "projects", "vendor_order": "manufacturer_orders",
    "purchase_order": "purchase_orders", "invoice": "invoices",
    "product": "inventory", "task": "tasks",
    "goods_receipt": "goods_receipts", "delivery_challan": "delivery_challans",
    "stock_count": "stock_counts",
}
COLLECTION_ENTITY = {v: k for k, v in ENTITY_COLLECTION.items()}

# Display names for the workflow builder and error messages.
ENTITY_LABELS = {
    "visitor": "Visitors", "lead": "Leads", "customer": "Customers",
    "quote": "Quotations", "sale": "Sales Orders", "project": "Projects",
    "vendor_order": "Vendor Orders", "purchase_order": "Purchase Orders",
    "invoice": "Invoices", "product": "Products", "task": "Tasks",
    "goods_receipt": "Goods Receipts", "delivery_challan": "Delivery Challans",
    "stock_count": "Stock Counts",
}

# The field that holds an entity's position in its workflow. Most records
# carry `stage`; these carry a `status` instead.
STAGE_FIELD = {
    "vendor_order": "status", "purchase_order": "status",
    "invoice": "status", "task": "status",
    "goods_receipt": "status", "delivery_challan": "status", "stock_count": "status",
}


def stage_field(entity: str) -> str:
    return STAGE_FIELD.get(entity, "stage")


# Entities whose stage list is a system state machine, not tenant vocabulary.
# Project P&L, committed spend, payroll/notification triggers and model
# validators key off these exact strings, so a tenant may configure
# everything ABOUT each stage (probability, guidance, required fields,
# allowed next stages, colour, automations) but never add, drop or rename
# one. Kept in sync with models.py by tests/test_workflow_engine.py.
LOCKED_STAGES: dict[str, list] = {
    "project": ["Survey", "Quoted", "Execution", "Review", "Closure", "Completed"],
    "vendor_order": ["Quoted", "Confirmed", "In Production", "Ready", "Dispatched", "Delivered", "Installed",
                     "Cancelled"],
    "purchase_order": ["Draft", "Issued", "Received", "Cancelled"],
    "invoice": ["Draft", "Sent", "Paid", "Cancelled"],
    "task": ["Pending", "In Progress", "Completed", "Rolled Over"],
    "goods_receipt": ["Expected", "Arrived", "Checked", "Received", "Cancelled"],
    "delivery_challan": ["Draft", "Dispatched", "Delivered", "Cancelled"],
    "stock_count": ["Draft", "Counted", "Approved", "Rejected", "Cancelled"],
}

# Collections that hold per-tenant business data and must always be scoped.
TENANT_COLLECTIONS = {
    "visitors", "leads", "architects", "quotes", "sales", "inventory", "tasks",
    "invoices", "credit_notes", "eway_bills", "recycle_bin", "meets", "meets_merge_archive", "contacts", "contact_merges", "dedupe_runs", "phone_fix_runs", "quote_lead_runs", "payment_reminder_log", "feedback_requests", "tally_cash_ledgers", "petty_cash", "quote_lines", "quote_costings", "dw_openings", "dw_surveys",
    "projects", "payments", "stock_movements", "material_receipts", "customers", "activities",
    "settings", "workflows", "attendance", "vendors", "floors",
    # Flows (flows.py): definitions and their run log.
    "flows", "flow_runs", "rr_cursors",
    # Auto-number counters (server._next_quote_no): one row per company and series, e.g. "quote_no:AF" / "quote_no:LK" (the running quotation number per prefix).
    "record_counters",
    # Approval processes (approvals.py, docs/APPROVALS.md): definitions and the requests sent through them.
    "approval_processes", "approval_requests",
    # Ask MADIO (ask_madio.py, docs/ASK_MADIO.md): one row per question asked and per record saved through it.
    "assistant_log",
    # Quotation drafts (quote_draft.py, docs/QUOTE_DRAFTS.md step 3): words a rep's swap taught the drafts, per division.
    "quote_draft_memory",
    # Goods receipts (docs/STOCK_FLOW.md): one per issued purchase order, Expected -> Received.
    "goods_receipts",
    # Warranties (docs/DATA_MODEL_FIXES.md fix 9): one stored record per completed project, terms per division.
    "warranties",
    # Opportunities (docs/DATA_MODEL_FIXES.md "Opportunities"): one deal per lead and division, owning stage / value /
    # owner / close date; quotations carry opportunity_id.
    "opportunities",
    # Payment allocations (docs/DATA_MODEL_FIXES.md): each receipt placed on invoices (payment_id, invoice_id, sale_id).
    "payment_allocations",
    # Assets (docs/DATA_MODEL_FIXES.md): what was installed, one per order-line unit; tickets carry asset_id.
    "assets",
    # Site visits (docs/DATA_MODEL_FIXES.md): work orders on site and their measurements.
    "site_visits",
    "measurements",
    # Finish selections (docs/DATA_MODEL_FIXES.md): Madio Architectural Plasters shade / texture / sheen per area.
    "finish_selections",
    # Timeline events (docs/DATA_MODEL_FIXES.md): one store for a record's notes, remarks, stages, calls, tasks, WhatsApp.
    "timeline_events",
    # Hybrid fulfilment (docs/HYBRID_FULFILMENT.md): order lines with their fulfilment status, the "raise vendor POs"
    # outbox, vendor purchase bills recorded at goods receipt, and vendor payments against a PO.
    "sales_order_items", "fulfilment_outbox", "vendor_bills", "vendor_payments",
    # Amendments to a sales order after conversion (sale_amendments.py, docs/SALE_AMENDMENTS.md).
    "sale_amendments",
    # Stock counts (stock_counts.py, docs/STOCK_FLOW.md): Draft -> Counted -> Approved, variances to the ledger.
    "stock_counts",
    # Stock sites' transfers (stock_sites.py, docs/STOCK_SITES.md): Draft -> Dispatched -> Received / Cancelled.
    "stock_transfers",
    # Sold-out batches (stock_sold_out.py): what each "Mark sold out" changed, so it can be undone.
    "stock_sold_out_runs", "stock_status_runs",
    # Product sets and the Sample Library (product_sets.py, samples.py, docs/PRODUCT_SETS_AND_SAMPLES.md).
    "product_sets", "samples", "sample_checkouts",
    # Architect Studio moodboards (server.py "ARCHITECT STUDIO"); items refer to products by code.
    "moodboards",
    "studio_kits",
    # Architect portal (studio_portal.py): architects' links and the client links they make.
    "studio_partner_links", "studio_client_links",
    # Stock clearance combos (clearance_combos.py, docs/CLEARANCE_COMBOS.md).
    "clearance_combos",
    "commission_rules", "commission_payouts",
    # The referring architect's / interior designer's share on a deal (referral_share.py, docs/REFERRAL_SHARE.md).
    "referral_shares",
    "teams", "roles", "audit_log", "notification_logs",
    # Call log (cold calls etc.) — server.py "Call log" section.
    "calls",
    # People extras: profile photos and links between customers / architects (people.py).
    "profile_photos", "people_links",
    # Team status heartbeats (presence.py).
    "presence",
    # The promoters' weekly meeting: minutes, topics, decisions, action items and sign-offs (promoter_meetings.py).
    "promoter_meetings",
    # Pictures of purchase order lines read from a vendor's PDF (po_reader.pdf_row_pictures).
    "po_pictures",
    # Attendance: per-person timings / work locations / tracking, holidays, route points (attendance_rules.py).
    "attendance_profiles", "holidays", "attendance_tracks",
    # Money requests (expenses.py / server.py "MONEY REQUESTS").
    "money_requests",
    "cashbooks", "cashbook_entries", "agent_tasks", "agent_conversations",
    "record_contacts", "saved_views", "recent_views", "custom_field_defs", "finance_payments",
    "project_daily_logs", "business_profiles", "purchase_orders",
    "sites", "cashbook_transactions", "manufacturer_orders", "vendor_rfqs", "order_sheets", "documents",
    # Doors & Windows manufacturer price lists (dw_price_list.py).
    "dw_price_lists",
    "discussions", "whatsapp_messages", "whatsapp_numbers", "whatsapp_conversations", "form_configs",
    # Canonical CRM v1 (models_canonical.py / api_canonical.py) — same
    # tenant_id chokepoint as everything else, just new collections.
    "crm_accounts", "crm_contacts", "crm_leads", "crm_opportunities",
    "crm_products", "crm_quotations", "crm_activities",
    # HR: attendance -> payroll (models_hr.py / api_hr.py) — separate from
    # the legacy "attendance" collection above, same tenant_id chokepoint.
    "hr_attendance_logs", "payroll_periods", "leave_requests",
    # Tally sync (Phase 5, tally.py / server.py) — per-tenant connection
    # settings and the sync idempotency ledger.
    "tally_connections", "tally_sync_runs", "tally_sync_items",
    "tally_connector_keys", "tally_imports", "tally_outbox", "tally_ledgers", "tally_purchases", "po_invoices",
    # Bill matching (bill_matching.py): who reviewed which mismatch, against which figures.
    "match_reviews",
    # Document inbox (doc_inbox.py): files read into a review queue, and each company's inbox settings.
    "doc_inbox", "doc_inbox_settings",
    # Wallets (prompt_1_wallets.md, models_wallet.py / api_wallets.py) —
    # petty-cash -> project cash-position ledger.
    "wallets", "wallet_transactions",
    # Budgets (prompt_3_budgets.md, models_budget.py / api_budget.py) —
    # cost-center spend control (budget/lines/overrides/transactions).
    "budgets", "budget_lines", "budget_overrides", "budget_transactions",
    # Delivery go-live (operations.py): service/warranty tickets and the
    # Furniture/MAP site surveys (D&W keeps dw_surveys).
    "service_tickets", "site_surveys",
    # Delivery challans (delivery_challans.py): goods sent against a sales order.
    "delivery_challans",
    # Go-live data load (go_live_import.py): each load and the records it archived.
    "data_resets", "data_reset_archive", "access_backups",
    # Product pictures added to already-loaded stock from the same books.
    "go_live_picture_runs",
    # Catalogues (catalogues.py): versions, and the links shared outside.
    "catalogues", "catalogue_shares", "quote_shares",
    "whatsapp_wa_templates", "whatsapp_broadcasts", "whatsapp_broadcast_recipients", "whatsapp_optouts",
    # Email campaigns (server.py "Email campaigns", docs/EMAIL_CAMPAIGNS.md).
    "email_campaigns", "email_campaign_recipients", "email_optouts", "email_test_sends",
    # Who agreed to WhatsApp offers, how and when (docs/WHATSAPP.md "Consent").
    "whatsapp_consents",
    # Partner brochures being rebranded (brochure_rebrand.py), until saved as a catalogue.
    "brochure_rebrands",
    # Virtual Catalogue (vendor_catalogue.py): MADIO's made-to-order products
    # imported from vendors' catalogues, and the imports waiting for review.
    "virtual_items", "catalogue_imports", "catalogue_import_items",
}

# Entities a tenant can define custom fields for. Values live on the record's
# own document (Lead.custom_fields / Customer.custom_fields / Project.custom_fields),
# not here.
CUSTOM_FIELD_ENTITIES = ["lead", "customer", "project"]

SYSTEM_TENANT = "system"          # reserved; never assigned to a business


# ── stage helpers ──────────────────────────────────────────────────────────
def stage_key(label: str) -> str:
    """'Adv Received' -> 'adv_received'. Stable id so labels can be renamed."""
    return re.sub(r"[^a-z0-9]+", "_", str(label or "").strip().lower()).strip("_")


def make_stage(label: str, *, terminal: bool = False, won: bool = False,
               color: str = "", probability: int | None = None) -> dict:
    return {
        "key": stage_key(label),
        "label": str(label).strip(),
        "terminal": bool(terminal),   # no further movement expected
        "won": bool(won),             # counts as a positive outcome in reports
        "color": color or "",
        # Chance a record at this stage reaches a won stage, 0-100. Drives the
        # weighted pipeline. None = not a forecast stage.
        "probability": probability,
        "guidance": "",               # "guidance for success" shown on the record's Path
        "required_fields": [],        # must be filled before a record can enter this stage
        "next": [],                   # stage keys allowed next; empty = any stage
    }


def _stages(*specs) -> list:
    """Each spec is a label, or (label, terminal, won[, probability])."""
    out = []
    for s in specs:
        if isinstance(s, tuple):
            out.append(make_stage(s[0], terminal=s[1], won=s[2],
                                  probability=s[3] if len(s) > 3 else None))
        else:
            out.append(make_stage(s))
    return out


def _p(label: str, probability: int):
    """A non-terminal stage with a forecast probability."""
    return (label, False, False, probability)


# Sensible starting workflows for a brand-new tenant. Generic on purpose — a
# business renames these to its own language rather than inheriting MADIO's.
DEFAULT_WORKFLOWS: dict[str, list] = {
    # The stage vocabularies below are the ones the app's own screens already
    # use (Leads/Pipeline/Visitors), so an unconfigured tenant sees the same
    # stages in the workflow builder as on the pages.
    "visitor":  _stages("New", "Qualified", "Quoted", "Negotiation",
                        ("Won", True, True), ("Lost", True, False),
                        ("Delivered", True, True)),
    "lead":     _stages(_p("New", 10), _p("Contacted", 20), _p("Qualified", 30),
                        _p("Quoted", 50), _p("Negotiation", 70),
                        ("Won", True, True, 100), ("Lost", True, False, 0)),
    # "Active" is a customer's success state — not terminal (they can go
    # dormant and come back), but it is what conversion reporting counts.
    "customer": _stages("Prospect", ("Active", False, True), ("Dormant", True, False)),
    "quote":    _stages(_p("New", 10), _p("Qualified", 30), _p("Quoted", 50),
                        _p("Negotiation", 70), ("Won", True, True, 100),
                        ("Lost", True, False, 0)),
    "sale":     _stages("Confirmed", "In Progress", "Delivered",
                        ("Completed", True, True), ("Cancelled", True, False)),
    "project":  _stages("Survey", "Quoted", "Execution", "Review", "Closure",
                        ("Completed", True, True)),
    "vendor_order": _stages("Quoted", "Confirmed", "In Production", "Ready", "Dispatched",
                            "Delivered", ("Installed", True, True), ("Cancelled", True, False)),
    "purchase_order": _stages("Draft", "Issued", ("Received", True, True),
                              ("Cancelled", True, False)),
    "invoice":  _stages("Draft", "Sent", ("Paid", True, True), ("Cancelled", True, False)),
    # An "Active" product is the sellable state — the one reports count.
    "product":  _stages("Draft", ("Active", False, True), ("Discontinued", True, False)),
    "task":     _stages("Pending", "In Progress", ("Completed", True, True), "Rolled Over"),
    # Stock reception and delivery (docs/STOCK_FLOW.md): each step hands work to a person (DEFAULT_RULES).
    "goods_receipt": _stages("Expected", "Arrived", "Checked", ("Received", True, True), ("Cancelled", True, False)),
    "delivery_challan": _stages("Draft", "Dispatched", ("Delivered", True, True), ("Cancelled", True, False)),
    # Stock counts: an approved count corrects the stock by the difference found (docs/STOCK_FLOW.md).
    "stock_count": _stages("Draft", "Counted", ("Approved", True, True), ("Rejected", True, False),
                           ("Cancelled", True, False)),
}


# Automation rules a company starts with until it saves its own (Admin -> Workflows). Each step of receiving and
# delivering goods becomes a task for the person responsible, due on the record's own date; the task closes itself
# when the record moves on (workflow_rules.STEP_TASK_ENTITIES).
def _task_rule(rid: str, name: str, stage: str, title: str, due_from: str = "", priority: str = "Medium",
               assign_to: str = "owner") -> dict:
    return {"id": rid, "name": name, "active": True, "trigger": "stage_enter", "stage": stage_key(stage),
            "actions": [{"type": "create_task", "title": title, "due_in_days": 0, "due_from": due_from,
                         "priority": priority, "assign_to": assign_to}]}


DEFAULT_RULES: dict[str, list] = {
    "goods_receipt": [
        _task_rule("grn-expected", "Goods expected", "Expected", "Receive goods: {po_no} ({items})",
                   "expected_date", "High"),
        _task_rule("grn-arrived", "Goods arrived", "Arrived", "Check {po_no} against the order (count, damage)"),
        _task_rule("grn-checked", "Goods checked", "Checked", "Put {po_no} into stock (Receive goods)"),
    ],
    "stock_count": [
        _task_rule("sc-draft", "Count started", "Draft", "Count the stock: {count_no} ({title})"),
        # The approver's task: the person the count names (stock_flow setting `count_approver` by default).
        _task_rule("sc-counted", "Count sent in", "Counted", "Approve stock count {count_no} ({title})",
                   priority="High", assign_to="approver"),
    ],
    "delivery_challan": [
        _task_rule("dc-draft", "Challan made", "Draft", "Pack and load {dc_no} for {customer}", "date", "High"),
        _task_rule("dc-dispatched", "Goods left", "Dispatched",
                   "Deliver {dc_no} to {customer} and bring back the signed copy", "date"),
    ],
}


def default_workflow(entity: str) -> list:
    stages = DEFAULT_WORKFLOWS.get(entity) or _stages("New", ("Done", True, True))
    return [{**s, "required_fields": list(s["required_fields"]), "next": list(s["next"])}
            for s in stages]


def validate_stages(stages: Any, entity: str = "", fields: Iterable[str] | None = None) -> list:
    """Normalise and sanity-check a stage list coming from an API caller.

    `entity` enables the locked-stage check; `fields`, when given, is the set
    of field names `required_fields` may reference."""
    if not isinstance(stages, list) or not stages:
        raise ValueError("stages must be a non-empty list")
    out, seen = [], set()
    for raw in stages:
        if isinstance(raw, str):
            raw = {"label": raw}
        if not isinstance(raw, dict):
            raise ValueError("each stage must be an object or a string")
        label = str(raw.get("label") or raw.get("name") or "").strip()
        if not label:
            raise ValueError("every stage needs a label")
        key = stage_key(raw.get("key") or label)
        if not key:
            raise ValueError(f"stage {label!r} produces an empty key")
        if key in seen:
            raise ValueError(f"duplicate stage: {label!r}")
        seen.add(key)
        out.append({
            "key": key, "label": label,
            "terminal": bool(raw.get("terminal")),
            "won": bool(raw.get("won")),
            "color": str(raw.get("color") or "")[:32],
            "probability": _probability(raw.get("probability"), label),
            "guidance": str(raw.get("guidance") or "").strip()[:2000],
            "required_fields": _field_list(raw.get("required_fields"), label, fields),
            "next": [stage_key(k) for k in (raw.get("next") or []) if stage_key(k)],
        })
    if len(out) > 40:
        raise ValueError("a workflow cannot have more than 40 stages")
    keys = {s["key"] for s in out}
    for s in out:
        unknown = [k for k in s["next"] if k not in keys]
        if unknown:
            raise ValueError(f"stage {s['label']!r} allows moving to unknown stage(s): {unknown}")
        s["next"] = [k for k in dict.fromkeys(s["next"]) if k != s["key"]]
    if entity in LOCKED_STAGES:
        want = [stage_key(x) for x in LOCKED_STAGES[entity]]
        if [s["key"] for s in out] != want:
            raise ValueError(
                f"{ENTITY_LABELS.get(entity, entity)} stages are fixed by the system "
                f"({', '.join(LOCKED_STAGES[entity])}); you can configure each stage "
                f"but not add, remove, rename or reorder them")
        for s, label in zip(out, LOCKED_STAGES[entity]):
            s["label"] = label
    return out


def with_locked_stages(entity: str, stages: list) -> list:
    """A saved workflow brought up to the system's fixed stage list: a stage
    the system added since it was saved (e.g. vendor orders' "Installed")
    comes in with its default settings, in the fixed order. Anything else is
    returned unchanged."""
    if entity not in LOCKED_STAGES:
        return stages
    want = [stage_key(x) for x in LOCKED_STAGES[entity]]
    if [s.get("key") for s in stages] == want:
        return stages
    saved = {s.get("key"): s for s in stages}
    defaults = {s["key"]: s for s in default_workflow(entity)}
    if not set(saved) <= set(want):
        return stages            # not a simple upgrade; leave it for an admin to fix
    return [saved.get(k) or defaults[k] for k in want]


def _probability(value: Any, label: str):
    if value is None or value == "":
        return None
    try:
        p = int(round(float(value)))
    except (TypeError, ValueError):
        raise ValueError(f"stage {label!r}: probability must be a number")
    if not 0 <= p <= 100:
        raise ValueError(f"stage {label!r}: probability must be between 0 and 100")
    return p


def _field_list(value: Any, label: str, fields: Iterable[str] | None) -> list:
    if not value:
        return []
    if not isinstance(value, list):
        raise ValueError(f"stage {label!r}: required_fields must be a list")
    out = list(dict.fromkeys(str(f).strip() for f in value if str(f).strip()))
    if fields is not None:
        allowed = set(fields)
        bad = [f for f in out if f not in allowed]
        if bad:
            raise ValueError(f"stage {label!r}: unknown field(s) {bad}")
    if len(out) > 20:
        raise ValueError(f"stage {label!r}: at most 20 required fields")
    return out


def stage_labels(stages: Iterable[dict]) -> list:
    return [s["label"] for s in stages]


def resolve_stage(stages: list, value: str) -> dict | None:
    """Match by key or label, case-insensitively — imported data is inconsistent."""
    v = str(value or "").strip()
    if not v:
        return None
    k = stage_key(v)
    for s in stages:
        if s["key"] == k or s["label"].lower() == v.lower():
            return s
    return None


# ── tenant scoping ─────────────────────────────────────────────────────────
def tenant_of(user: dict | None) -> str:
    """The tenant a request acts within. Comes from the user record only."""
    return str((user or {}).get("tenant_id") or "").strip()


def scope(query: dict | None, collection: str, user: dict | None) -> dict:
    """
    Add the tenant filter to a Mongo query.

    Fail closed: a caller with no tenant gets a query that cannot match, so a
    missing tenant shows an empty screen instead of every customer's data.
    """
    q = dict(query or {})
    if collection not in TENANT_COLLECTIONS:
        return q
    tid = tenant_of(user)
    if not tid:
        q["tenant_id"] = "__no_tenant__"
        return q
    q["tenant_id"] = tid
    return q


def stamp(doc: dict, collection: str, user: dict | None) -> dict:
    """Attach the tenant to a document being written."""
    if collection in TENANT_COLLECTIONS:
        tid = tenant_of(user)
        if tid:
            doc["tenant_id"] = tid
    return doc


def slugify_tenant(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(name or "").strip().lower()).strip("-")
    return s or "tenant"
