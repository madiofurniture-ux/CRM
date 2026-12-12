"""
Bulk CSV export/import engine for Leads and Customers.

Two entities, one engine: export streams every tenant-owned document (base
fields + active custom fields) as CSV without buffering the whole result set;
import parses an uploaded CSV, lets the caller map its columns onto known
fields (base or custom), and commits row-by-row so one bad row doesn't sink
the whole file — the response reports exactly which rows failed and why.

Reuses lifecycle.csv_cell (CSV-injection guarding) and lifecycle.from_csv
(whole-buffer parse — fine for import since the upload is already fully in
memory as UploadFile bytes; only export needs a true streaming writer).
"""
from __future__ import annotations

import csv
import io
import logging
from typing import Any, AsyncGenerator, Optional

from pydantic import ValidationError

import finance_lineage
import lifecycle as lc
import material_stock
import tenancy
from models import (LeadCreate, CustomerCreate, new_id, now_iso,
                    PO_COMMITTED_STATUSES, MO_COMMITTED_STATUSES)

logger = logging.getLogger("madio")

# ponytail: fixed caps — raise or move to chunked/background processing if a
# real import ever needs more than this in one file.
MAX_IMPORT_ROWS = 20_000
MAX_IMPORT_BYTES = 5 * 1024 * 1024

ENTITY_CONFIG = {
    "leads": {
        "collection": "leads",
        "custom_entity": "lead",
        "create_model": LeadCreate,
        # Mirrors make_crud(api, "leads", ..., owner_field="assigned_to") —
        # a caller scoped to "own"/"team" must not export/import outside it.
        "owner_field": "assigned_to",
        "base_fields": [
            "id", "created_at", "date", "name", "phone", "source", "reference",
            "stage", "follow_up_date", "remarks", "assigned_to", "attended_by",
            "confidence_level", "team_id", "visitor_id", "value",
        ],
    },
    "customers": {
        "collection": "customers",
        "custom_entity": "customer",
        "create_model": CustomerCreate,
        # No owner_field on make_crud's customers registration either — "own"/
        # "team" scope already behaves like "all" for customers app-wide.
        "owner_field": None,
        "base_fields": [
            "id", "created_at", "name", "phone", "email", "address", "gstin",
            "division", "stage", "lead_id", "first_sale_id", "customer_since",
            "lifetime_value", "balance", "remarks", "confidence_level", "team_id",
            "gender", "maps_url", "lat", "lng", "alt_contact_name", "alt_phone",
        ],
    },
}


def _owner_scoped(query: dict, cfg: dict, owners: Optional[list]) -> dict:
    """Add the "own"/"team" permission-scope filter to a query — same
    restriction make_crud's _list/_update apply via owner_field/_scope_owners.
    `owners=None` means no restriction ("all" scope, or the entity has no
    owner_field); a list restricts to those owner-field values."""
    if owners is not None and cfg.get("owner_field"):
        query[cfg["owner_field"]] = {"$in": owners}
    return query


async def _custom_defs(db, entity: str, user: dict) -> list[dict]:
    q = tenancy.scope({"entity": ENTITY_CONFIG[entity]["custom_entity"], "active": True},
                       "custom_field_defs", user)
    return await db.custom_field_defs.find(q, {"_id": 0}).sort("order", 1).to_list(200)


async def export_fields(db, entity: str, user: dict) -> list[str]:
    base = ENTITY_CONFIG[entity]["base_fields"]
    defs = await _custom_defs(db, entity, user)
    return base + [d["key"] for d in defs]


def _row_values(doc: dict, fields: list[str], custom_keys: set[str]) -> list[str]:
    custom = doc.get("custom_fields") or {}

    def value(f):
        if f in custom_keys:
            return custom.get(f)
        if f == "confidence_level":
            # Stored as a 0-100 percentage (the star widget's own bucket
            # values), but nobody who isn't reading this code thinks in
            # percentages — the CSV should show the same 1-5 stars the UI
            # does, both so it reads sensibly and so re-importing an
            # unedited export round-trips cleanly.
            stars = lc.confidence_stars(doc.get(f))
            return stars or ""
        return doc.get(f)

    return [lc.csv_cell(value(f)) for f in fields]


async def stream_csv_rows(db, entity: str, user: dict, owners: Optional[list] = None,
                          also: Optional[dict] = None) -> AsyncGenerator[str, None]:
    cfg = ENTITY_CONFIG[entity]
    defs = await _custom_defs(db, entity, user)
    custom_keys = {d["key"] for d in defs}
    fields = cfg["base_fields"] + list(custom_keys)

    header_buf = io.StringIO()
    csv.writer(header_buf).writerow(fields)
    yield header_buf.getvalue()

    q = _owner_scoped(tenancy.scope({}, cfg["collection"], user), cfg, owners)
    if also:
        q = {"$and": [q, also]}          # a further limit from the caller's Role (its divisions)
    cursor = db[cfg["collection"]].find(q, {"_id": 0}).batch_size(500)
    async for doc in cursor:
        buf = io.StringIO()
        csv.writer(buf).writerow(_row_values(doc, fields, custom_keys))
        yield buf.getvalue()


CASHBOOK_ENTRY_FIELDS = [
    "id", "created_at", "cashbook_id", "type", "amount", "category",
    "payment_mode", "remark", "receipt_url", "entry_person",
    "status", "approved_by", "approved_at", "custodian_upi_id", "payout_utr",
]


# ---------- Cashbook masking (privacy mode) ----------
# The cashbook IS the ledger mask_pnl redacts a summary of. Same tenant, same
# user, same `cashbook:view` grant — so a viewer whose P&L just hid
# approved_petty_cash could open the wallet the P&L deep-links to
# (Cashbook.jsx honours ?book=<id>) and add the CASH_OUT lines back up by
# hand. c155c78 recorded that as a known residual; this closes it by masking
# the ledger itself under the same mask_other flag.
#
# What goes, and why nothing left over inverts to the figure:
#   * entry `amount` — on BOTH directions. The CASH_OUT side sums straight to
#     approved_petty_cash; the CASH_IN side is the Other-settlement credit
#     paid into the wallet, which is why mask_pnl already dropped the whole of
#     recent_entries rather than just its debits.
#   * `current_balance` and `initial_balance` on the wallet — the balance is
#     the running result of those same lines, so
#         approved_out = initial_balance + top_ups - current_balance
#     and on a wallet that was never topped up that collapses to a plain
#     subtraction of two visible numbers. This is the total_collected defect
#     from mask_settlement one collection over: a figure that "reconciles" is
#     a figure that inverts.
#
# What stays: every non-monetary column (date, category, mode, remark, staff,
# status, type) and `imprest_limit`, a configured policy ceiling that is an
# input to the wallet rather than a result of its spend — the same line
# mask_pnl draws when it keeps contract_value.
#
# Masked fields are None, not 0 and not dropped, matching mask_pnl and
# mask_settlement: a zero would render as a real figure and read as "no
# spend", which is worse than an obvious redaction.
CASHBOOK_ENTRY_MASKED_FIELDS = ("amount",)
CASHBOOK_MASKED_FIELDS = ("current_balance", "initial_balance")


def mask_cashbook_entry(entry: dict) -> dict:
    """Redact the amount from one cashbook ledger line. Returns a new dict."""
    return {**entry, **{f: None for f in CASHBOOK_ENTRY_MASKED_FIELDS}}


def mask_cashbook(book: dict) -> dict:
    """Redact a wallet's balance figures. Returns a new dict — make_crud's
    list hands out shared references, so this must never mutate in place."""
    return {**book, **{f: None for f in CASHBOOK_MASKED_FIELDS}}


async def stream_cashbook_entries_csv(db, user: dict, mask_other: bool = True) -> AsyncGenerator[str, None]:
    """Export-only — deliberately no import counterpart. A generic CSV
    import would insert_one straight into cashbook_entries and skip the
    $inc balance/approval side effects that cashbook_top_up/expense/approve
    enforce, silently corrupting a book's running balance.

    Masked by default for the same reason the P&L export is: an export that
    ignored privacy mode would be a one-click bypass of the on-screen mask."""
    header_buf = io.StringIO()
    csv.writer(header_buf).writerow(CASHBOOK_ENTRY_FIELDS)
    yield header_buf.getvalue()

    cursor = db.cashbook_entries.find(
        tenancy.scope({}, "cashbook_entries", user), {"_id": 0}).sort("created_at", -1).batch_size(500)
    async for doc in cursor:
        if mask_other:
            doc = mask_cashbook_entry(doc)
        buf = io.StringIO()
        csv.writer(buf).writerow([lc.csv_cell(doc.get(f)) for f in CASHBOOK_ENTRY_FIELDS])
        yield buf.getvalue()


PROJECT_PNL_FIELDS = [
    "project_id", "project_no", "customer", "stage", "contract_value",
    "approved_petty_cash", "gross_profit", "margin_pct", "float_balance",
    "pending_petty_cash", "wallet_count",
]


async def compute_project_pnl(db, user: dict) -> dict:
    """Project profitability: Project.value is the contract/deal revenue
    (there is no separate Deal collection in this codebase — a Project IS
    the deal record); direct site cost is approved CASH_OUT spend on the
    Cashbook wallet(s) linked to that project via Cashbook.project_id.

    Pending CASH_OUT entries never affect realized margin (they haven't
    debited any wallet yet — see cashbook_expense/cashbook_entry_approve in
    server.py) but do count toward `pending_petty_cash` exposure, so an
    approval backlog is visible before it lands."""
    projects = await db.projects.find(tenancy.scope({}, "projects", user), {"_id": 0}).to_list(5000)
    books = await db.cashbooks.find(tenancy.scope({}, "cashbooks", user), {"_id": 0}).to_list(5000)
    payouts = await db.commission_payouts.find(
        tenancy.scope({"project_id": {"$ne": ""}}, "commission_payouts", user), {"_id": 0}).to_list(20000)
    # Material/procurement spend committed against a project. Draft and
    # Cancelled POs are excluded (see PO_COMMITTED_STATUSES) — a draft is not
    # yet money the business owes anyone.
    pos = await db.purchase_orders.find(
        tenancy.scope({"project_id": {"$ne": ""}}, "purchase_orders", user), {"_id": 0}).to_list(20000)
    # Work placed with a manufacturer against a project is the same kind of
    # committed cost as a PO, so it lands in the same material_cost line
    # rather than a parallel one.
    mos = await db.manufacturer_orders.find(
        tenancy.scope({"project_id": {"$ne": ""}}, "manufacturer_orders", user), {"_id": 0}).to_list(20000)

    books_by_project: dict[str, list[dict]] = {}
    for b in books:
        pid = b.get("project_id") or ""
        if not pid:
            continue
        books_by_project.setdefault(pid, []).append(b)

    payouts_by_project: dict[str, list[dict]] = {}
    for pay in payouts:
        payouts_by_project.setdefault(pay.get("project_id", ""), []).append(pay)

    material_by_project: dict[str, float] = {}
    for po in pos:
        if po.get("status") not in PO_COMMITTED_STATUSES:
            continue
        pid = po.get("project_id") or ""
        material_by_project[pid] = round(
            material_by_project.get(pid, 0.0) + lc.po_net(po), 2)
    # Both cost lines are before GST (input GST is claimed back), the same
    # basis as revenue below and as finance_lineage: one column, one meaning.
    # A vendor order costed through its committed PO is one purchase, counted once (finance_lineage.counted_mos).
    for mo in finance_lineage.counted_mos(pos, mos):
        if mo.get("status") not in MO_COMMITTED_STATUSES:
            continue
        pid = mo.get("project_id") or ""
        material_by_project[pid] = round(
            material_by_project.get(pid, 0.0) + lc.mo_net(mo), 2)

    # Stock material used on a project (MAP paint issued from the shelf, less what came back,
    # docs/MATERIAL_STOCK.md) is material cost too: bought into stock, not on the project's PO.
    use_moves = await db.stock_movements.find(
        tenancy.scope({"project_use": True, "type": {"$in": list(material_stock.USE_TYPES)}}, "stock_movements", user),
        {"_id": 0}).to_list(50000)
    stock_material = material_stock.used_by_project(use_moves)
    for pid, cost in stock_material.items():
        material_by_project[pid] = round(material_by_project.get(pid, 0.0) + cost, 2)

    book_ids = [b["id"] for b in books if b.get("project_id")]
    book_project = {b["id"]: b.get("project_id") or "" for b in books}
    # Both CASH_IN and CASH_OUT — the ledger view needs full history, even
    # though only CASH_OUT feeds the margin/category math below. An entry
    # belongs to a project when it is tagged with one itself (a money-request
    # payout from any wallet carries its project_id), else when its wallet is
    # linked to that project.
    entries = await db.cashbook_entries.find(
        tenancy.scope({"$or": [{"cashbook_id": {"$in": book_ids}}, {"project_id": {"$nin": ["", None]}}]},
                      "cashbook_entries", user),
        {"_id": 0}).to_list(50000)
    entries_by_project: dict[str, list[dict]] = {}
    for e in entries:
        pid = e.get("project_id") or book_project.get(e.get("cashbook_id"), "")
        if pid:
            entries_by_project.setdefault(pid, []).append(e)
    # Flat Petty Cash vouchers tagged to a project (the older ledger, kept
    # read-only) are project spend too; they never reached this P&L before.
    petty = await db.petty_cash.find(
        tenancy.scope({"project_id": {"$nin": ["", None]}, "kind": "Out"}, "petty_cash", user),
        {"_id": 0}).to_list(50000)
    petty_by_project: dict[str, list[dict]] = {}
    for v in petty:
        petty_by_project.setdefault(v["project_id"], []).append(v)

    out = []
    total_revenue = total_approved = total_pending = 0.0
    total_approved_incentives = total_pending_incentives = 0.0
    for p in projects:
        pid = p["id"]
        pbooks = books_by_project.get(pid, [])
        pentries = entries_by_project.get(pid, [])
        # A manufacturer disbursement paid out of a site wallet debits that
        # wallet for real (the money left, so float_balance below must move),
        # but it is NOT a second cost: the order it settles is already in
        # material_cost. Counting the ledger line too would charge the same
        # rupee to the project twice and understate margin by the amount paid.
        pouts = [e for e in pentries
                 if e.get("type") == "CASH_OUT" and not e.get("manufacturer_order_id")
                 and not e.get("pnl_exclude")]
        ppetty = petty_by_project.get(pid, [])
        approved = sum(e["amount"] for e in pouts if e.get("status") == "Approved") \
            + sum(lc.money(v.get("amount")) for v in ppetty if v.get("status", "Approved") == "Approved")
        pending = sum(e["amount"] for e in pouts if e.get("status") == "Pending") \
            + sum(lc.money(v.get("amount")) for v in ppetty if v.get("status") == "Pending")
        float_balance = sum(b.get("current_balance", 0) for b in pbooks)
        imprest_limit_total = sum(b.get("imprest_limit", 0) or 0 for b in pbooks)
        revenue = lc.net_of_gst(p)
        gross_profit = revenue - approved
        margin_pct = round((gross_profit / revenue) * 100, 2) if revenue else 0.0

        by_category: dict[str, float] = {}
        for e in pouts:
            if e.get("status") != "Approved":
                continue
            cat = e.get("category") or "Other"
            by_category[cat] = by_category.get(cat, 0) + e["amount"]
        for v in ppetty:
            if v.get("status", "Approved") == "Approved":
                cat = v.get("category") or "Other"
                by_category[cat] = by_category.get(cat, 0) + lc.money(v.get("amount"))

        recent_entries = sorted(pentries, key=lambda e: e.get("created_at", ""), reverse=True)[:10]

        ppayouts = payouts_by_project.get(pid, [])
        approved_incentives = sum(pay["commission_amount"] for pay in ppayouts if pay.get("status") in ("Approved", "Paid"))
        pending_incentives = sum(pay["commission_amount"] for pay in ppayouts if pay.get("status") == "Earned")
        # Realized margin at closure: contract revenue, less committed
        # material/PO cost, less approved float (petty cash) debits, less
        # accrued incentives.
        material_cost = material_by_project.get(pid, 0.0)
        net_margin = round(revenue - material_cost - approved - approved_incentives, 2)

        total_revenue += revenue
        total_approved += approved
        total_pending += pending
        total_approved_incentives += approved_incentives
        total_pending_incentives += pending_incentives

        out.append({
            "project_id": pid, "project_no": p.get("project_no", ""),
            "customer": p.get("customer", ""), "stage": p.get("stage", ""),
            "division": p.get("division", ""),
            "contract_value": revenue, "approved_petty_cash": approved,
            # Not masked: procurement spend is the official, invoiceable leg
            # (same reasoning as the bank-transfer component in
            # mask_settlement) and it does not reconstruct the masked
            # field-settlement figure on its own — every quantity that would
            # (gross_profit, margin_pct, net_margin) is masked alongside it.
            "material_cost": material_cost,
            "stock_material_cost": stock_material.get(pid, 0.0),
            "gross_profit": gross_profit, "margin_pct": margin_pct,
            "net_margin": net_margin,
            # Survives masking: the lifecycle pipeline only needs to know
            # whether spend exists, not how much, so it stays usable in a
            # masked view without exposing the figure itself.
            "has_approved_spend": approved > 0,
            "approved_incentives": approved_incentives, "pending_incentives": pending_incentives,
            "float_balance": float_balance, "pending_petty_cash": pending,
            "wallet_count": len(pbooks), "wallet_ids": [b["id"] for b in pbooks],
            "imprest_limit_total": imprest_limit_total,
            "category_breakdown": [{"category": k, "amount": v} for k, v in
                                    sorted(by_category.items(), key=lambda kv: -kv[1])],
            "recent_entries": [{
                "date": e.get("created_at", ""), "payee": e.get("entry_person", ""),
                "category": e.get("category", ""), "amount": e.get("amount", 0),
                "status": e.get("status", ""), "type": e.get("type", ""),
            } for e in recent_entries],
            "incentive_payouts": [{
                "id": pay.get("id", ""), "payee": pay.get("payee", ""),
                "payee_type": pay.get("payee_type", ""), "amount": pay.get("commission_amount", 0),
                "status": pay.get("status", ""),
            } for pay in ppayouts],
        })

    out.sort(key=lambda r: -r["contract_value"])
    aggregate_margin = round(((total_revenue - total_approved) / total_revenue) * 100, 2) if total_revenue else 0.0
    return {
        "summary": {
            "total_contract_revenue": total_revenue,
            "total_field_settlement_spend": total_approved,
            "aggregate_margin_pct": aggregate_margin,
            "pending_exposure": total_pending,
            "total_approved_incentives": total_approved_incentives,
            "total_pending_incentives": total_pending_incentives,
        },
        "projects": out,
    }


def mask_pnl(pnl: dict) -> dict:
    """Redact field-settlement spend from a P&L payload for a masked viewer.

    Blanking `approved_petty_cash` alone leaks it right back, because every
    other spend-derived figure in the same payload inverts trivially:

        approved_petty_cash = contract_value - gross_profit
                            = contract_value * (1 - margin_pct/100)
                            = contract_value - net_margin - approved_incentives
                            = sum(category_breakdown amounts)

    and the same holds in aggregate via `aggregate_margin_pct` against
    `total_contract_revenue`. So the mask has to take the whole derived
    family, not just the headline field. `recent_entries` goes too: it
    itemises the very CASH_OUT lines that add up to the figure, and its
    CASH_IN side carries Other-settlement credits.

    `float_balance` (the sum of the linked wallets' current balances) goes
    too. It is not spend, but it is what spend leaves behind: paired with an
    opening balance — which the person who created the wallet knows by
    construction — it gives back the movement through it. Masking it here
    keeps the boundary the same on both surfaces, so closing the ledger leak
    in the Cashbook routes cannot be walked around via this report.

    Revenue, pending exposure and incentives are NOT masked — they are
    separate quantities that do not reconstruct spend on their own.

    Masked-out fields are None rather than 0: a zero would render as a real
    figure and read as "no spend". Mutates and returns `pnl`.
    """
    pnl["summary"].update(total_field_settlement_spend=None, aggregate_margin_pct=None)
    for row in pnl["projects"]:
        row.update(approved_petty_cash=None, gross_profit=None, margin_pct=None,
                   net_margin=None, float_balance=None,
                   category_breakdown=[], recent_entries=[])
    return pnl


async def stream_project_pnl_csv(db, user: dict, mask_other: bool = True) -> AsyncGenerator[str, None]:
    """Masked by default: an export that ignored privacy mode would be a
    one-click bypass of the on-screen mask."""
    pnl = await compute_project_pnl(db, user)
    if mask_other:
        pnl = mask_pnl(pnl)
    header_buf = io.StringIO()
    csv.writer(header_buf).writerow(PROJECT_PNL_FIELDS)
    yield header_buf.getvalue()
    for row in pnl["projects"]:
        buf = io.StringIO()
        csv.writer(buf).writerow([lc.csv_cell(row.get(f)) for f in PROJECT_PNL_FIELDS])
        yield buf.getvalue()


def suggest_mapping(headers: list[str], base_fields: list[str], custom_defs: list[dict]) -> dict[str, str]:
    """Case-insensitive match of each CSV header to a base field or a custom
    field's key/label; unmatched headers map to "" (skip)."""
    targets: dict[str, str] = {f.lower(): f for f in base_fields if f != "created_at"}
    for d in custom_defs:
        targets.setdefault(d["key"].lower(), d["key"])
        targets.setdefault(d["label"].lower(), d["key"])

    out = {}
    for h in headers:
        hl = h.strip().lower()
        if hl in targets:
            out[h] = targets[hl]
            continue
        match = next((field for key, field in targets.items() if key in hl or hl in key), "")
        out[h] = match
    return out


async def preview_import(db, entity: str, user: dict, csv_text: str) -> dict:
    cfg = ENTITY_CONFIG[entity]
    rows = lc.from_csv(csv_text)
    headers = list(rows[0].keys()) if rows else []
    defs = await _custom_defs(db, entity, user)
    fields = [f for f in cfg["base_fields"] if f != "created_at"] + [d["key"] for d in defs]
    return {
        "headers": headers,
        "sample_rows": rows[:5],
        "suggested_mapping": suggest_mapping(headers, cfg["base_fields"], defs),
        "fields": fields,
        "row_count": len(rows),
    }


async def commit_import(db, entity: str, user: dict, csv_text: str, mapping: dict[str, str],
                         owners: Optional[list] = None) -> dict:
    cfg = ENTITY_CONFIG[entity]
    defs = await _custom_defs(db, entity, user)
    custom_keys = {d["key"] for d in defs}
    rows = lc.from_csv(csv_text)
    if len(rows) > MAX_IMPORT_ROWS:
        rows = rows[:MAX_IMPORT_ROWS]

    imported = updated = failed = 0
    errors: list[dict] = []

    for i, raw in enumerate(rows, start=2):  # row 1 is the header
        record: dict[str, Any] = {}
        custom: dict[str, Any] = {}
        row_id = ""
        try:
            for header, value in raw.items():
                field = mapping.get(header, "")
                if not field:
                    continue
                if field == "id":
                    row_id = str(value or "").strip()
                    continue
                # A blank cell means "no data for this field", not the literal
                # string "" — passed through, it crashes a numeric field
                # (Pydantic won't parse "" as a float, even when the field
                # has a default) and, on an update, would overwrite an
                # existing value with nothing just because this particular
                # file left it blank. Leaving the key out entirely lets the
                # model's own default apply on create, and leaves the
                # existing value alone on update.
                if str(value or "").strip() == "":
                    continue
                if field == "confidence_level":
                    # The cell holds the 1-5 stars a person actually sees and
                    # enters in the UI (see _row_values' export side) — not
                    # the 0-100 percentage the field stores internally.
                    record[field] = lc.pct_from_stars(value)
                elif field in custom_keys:
                    custom[field] = value
                else:
                    record[field] = value
            if custom:
                record["custom_fields"] = custom

            existing = None
            if row_id:
                # Out-of-scope id reads as "not found" — same 404-not-403
                # convention make_crud's _update uses, so a caller can't
                # probe which ids exist outside their own scope.
                owned = _owner_scoped(tenancy.scope({"id": row_id}, cfg["collection"], user), cfg, owners)
                existing = await db[cfg["collection"]].find_one(owned)
            if existing:
                merged = {**existing, **record}
                validated = cfg["create_model"](**merged).model_dump()
                updates = {k: validated[k] for k in record if k in validated}
                await db[cfg["collection"]].update_one(owned, {"$set": updates})
                updated += 1
            else:
                validated = cfg["create_model"](**record).model_dump()
                validated["id"] = new_id()
                validated["created_at"] = now_iso()
                tenancy.stamp(validated, cfg["collection"], user)
                await db[cfg["collection"]].insert_one(dict(validated))
                imported += 1
        except ValidationError as e:
            failed += 1
            msg = "; ".join(f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors())
            errors.append({"row": i, "error": msg})
        except ValueError as e:
            # pct_from_stars rejects an out-of-range/unparseable confidence
            # cell before the row ever reaches model validation.
            failed += 1
            errors.append({"row": i, "error": str(e)})
        except Exception:  # noqa: BLE001 — one bad row must never abort the batch
            logger.exception("csv_engine.commit_import: row %d failed", i)
            failed += 1
            errors.append({"row": i, "error": "Import failed — see server log"})

    return {"imported": imported, "updated": updated, "failed": failed, "errors": errors}
