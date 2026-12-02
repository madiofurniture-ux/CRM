"""Pull new leads and quotations from the "AF Sheet" Google Sheet log into the real CRM.

Why
---
The Furniture team's walk-in/quotation log (Google Sheet "AF Sheet": tabs Visitors, 2024/2025/2026 MF Quotes)
runs ahead of the CRM — rows get written there as they happen, but not every one makes it into the app as a
real Lead or Quotation. This adds exactly the rows that are genuinely missing, through the app's own create
routes (not a raw Mongo write), so tenancy, validation, phone-uniqueness and permissions all behave exactly as
they would if someone typed the row into the New Lead / New Quotation form by hand.

This is NOT backend/tools/load_af_sheet.py or migrate_from_sheets.py — those two write straight to MongoDB,
skip tenancy.stamp() entirely, and were found (2026-11) to leave documents with no tenant_id, which the app
can never see (tenancy.scope "fails closed"). See backend/tools/find_tenantless_docs.py to check for leftovers
of that. This tool goes through server.py's real POST /leads, POST /quotes and POST /quote-lines handlers.

What it does
------------
Reads two JSON files prepared from the sheet (see --visitors / --quotes), one row per Visitors/Navaki row and
per MF-Quotes-tab row respectively, each carrying at least: "source" (which tab it came from), "name",
"location", "phone" (already normalised to 10 digits or ""), "reference", "requirement", "attend_person",
"date" (ISO, leads) or "quote_date"/"visit_date" (quotes), "remarks", "status", "ticket_value", and for quotes
"quote_no". Extra keys are ignored. Rows with "date_ok": false still import (an unparseable date is dropped,
not the whole row) unless they have neither a usable date nor a phone nor a name.

For each visitor row: skips it if a Customer or Lead already has that phone number; otherwise creates a Lead
(through the real POST /leads handler) with source/reference mapped from the sheet's free-text "Reference"
column (a recognised channel word -> source; anything else -> source="Referral", reference=that text; an
"Ar "-prefixed reference -> source="Architect"). A row with no usable phone still gets a Lead, with
check_with_manager=True (same escape hatch the New Lead form offers), rather than being silently dropped.

For each quotation row: skips it if a Quote with that exact quote_no already exists; otherwise creates a Quote
(through POST /quotes, so the Payment Schedule / PDF / division preset all compute correctly) and ONE quote
line through POST /quote-lines carrying the sheet's Ticket Value as a single summary amount — the sheet has no
itemized products, so this is explicitly an approximation (see docs/QUOTATIONS.md note added alongside this).

Division is read from the sheet's free-text "Requirement" column (Furniture / D&W / MAP via the same aliases
quotation_templates.division_key already uses); anything unrecognised defaults to Furniture, since the log is
kept by the Furniture studio.

Safety
------
Dry-run by default: every row is matched and reported, nothing is written. Pass --commit to actually create
records. Never deletes or edits an existing record — this only ever adds what's missing.

Usage
-----
    python backend/tools/import_af_sheet_log.py --visitors visitors.json --quotes quotes.json
    python backend/tools/import_af_sheet_log.py --visitors visitors.json --quotes quotes.json --commit
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

env_path = BACKEND / ".env"
if env_path.exists():
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

from fastapi import HTTPException  # noqa: E402
from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402
from pydantic import ValidationError  # noqa: E402

import server  # noqa: E402
import tenancy  # noqa: E402
from models import LeadCreate, QuoteCreate, QuoteLineCreate  # noqa: E402


def _err_text(e: Exception) -> str:
    if isinstance(e, HTTPException):
        return str(e.detail)
    if isinstance(e, ValidationError):
        return "; ".join(err["msg"] for err in e.errors())
    return str(e)

CHANNEL_WORDS = {
    "insta": "Instagram", "instagram": "Instagram", "insta page": "Instagram",
    "walk-in": "Walk-in", "walk in": "Walk-in", "walkin": "Walk-in",
    "facebook": "Facebook", "fb": "Facebook", "google": "Google", "whatsapp": "WhatsApp",
    "website": "Website", "phone": "Phone", "cold call": "Cold Call", "site visit": "Site Visit",
}


def route(method: str, path: str):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise RuntimeError(f"route not found: {method} {path}")


def map_source(reference: str) -> tuple[str, str]:
    """(source, reference) for LeadCreate from the sheet's free-text Reference column."""
    text = str(reference or "").strip()
    low = text.lower()
    if not text or text == "-":
        return "Other", ""
    if low in CHANNEL_WORDS:
        return CHANNEL_WORDS[low], ""
    if re.match(r"^ar[.\s]", low) or low.startswith("architect"):
        return "Architect", text
    return "Referral", text


def map_division(requirement: str) -> str:
    # qt.division_key() always returns *something* (it falls back to "Furniture" itself), so it can't tell
    # us "no match" — this checks the distinctive D&W/MAP keywords directly instead, and defaults to
    # Furniture for everything else (Sofa, Dining, Mirrors, Artificial Plants, ...), same as the log itself
    # is kept by the Furniture studio.
    low = str(requirement or "").lower()
    if "d&w" in low or "door" in low or "window" in low or "aluminium" in low or "aluminum" in low:
        return "D&W"
    if "map" == low.strip() or "texture" in low or "plaster" in low or "cimento" in low or "paint" in low:
        return "MAP"
    return "Furniture"


def norm_phone(value: str) -> str:
    digits = re.sub(r"\D", "", str(value or ""))
    return digits[-10:] if len(digits) >= 10 else ""


async def existing_phone_owner(db, user: dict, phone: str) -> str | None:
    if not phone:
        return None
    cust = await db.customers.find_one(tenancy.scope({"phone": phone}, "customers", user), {"_id": 0, "name": 1})
    if cust:
        return f"customer {cust.get('name', '')!r}"
    lead = await db.leads.find_one(tenancy.scope({"phone": phone}, "leads", user), {"_id": 0, "name": 1})
    if lead:
        return f"lead {lead.get('name', '')!r}"
    return None


async def import_visitors(db, user: dict, rows: list[dict], commit: bool) -> dict:
    create = route("POST", "/api/leads")
    counts = {"created": 0, "skip_existing_phone": 0, "skip_blank_name": 0, "error": 0}
    for row in rows:
        name = str(row.get("name") or "").strip()
        if not name:
            counts["skip_blank_name"] += 1
            continue
        phone = norm_phone(row.get("phone"))
        owner = await existing_phone_owner(db, user, phone) if phone else None
        if owner:
            counts["skip_existing_phone"] += 1
            continue
        if row.get("source") == "Navaki":
            # The Navaki-tab rows carry no Reference/Requirement/Remarks columns at all — just who/where/when,
            # via the "refers" field (CLAUDE.md's "Navaki walk-ins": a referral partner, tracked here as a
            # plain Referral reference since Lead has no referred_by field of its own — that's Visitor-only).
            source, reference = "Referral", (str(row.get("refers") or "").strip() or "Navaki")
        else:
            source, reference = map_source(row.get("reference"))
        payload = dict(
            name=name, phone=phone, check_with_manager=not bool(phone),
            source=source, reference=reference or name,
            division=map_division(row.get("requirement")), requirement=str(row.get("requirement") or ""),
            location=str(row.get("location") or "")[:120] or "Not given",
            date=row.get("date") if row.get("date_ok") else "", attended_by=str(row.get("attend_person") or ""),
            remarks=f"Imported from the AF Sheet log ({row.get('source', '')} #{row.get('sl_no', '')}). "
                    + str(row.get("remarks") or "")[:400],
        )
        if not commit:
            counts["created"] += 1
            continue
        try:
            await create(LeadCreate(**payload), user=user)
            counts["created"] += 1
        except Exception as e:  # noqa: BLE001 — real sheet data trips edge cases (bad names, bad phones)
            # we want reported and skipped, not a crashed import run partway through 1000+ rows.
            counts["error"] += 1
            print(f"    lead error ({name!r}, phone {phone or '(none)'}): {_err_text(e)}")
    return counts


async def import_quotes(db, user: dict, rows: list[dict], commit: bool) -> dict:
    create_quote = route("POST", "/api/quotes")
    create_line = route("POST", "/api/quote-lines")
    counts = {"created": 0, "skip_existing_no": 0, "skip_no_quote_no": 0, "error": 0}
    for row in rows:
        qno = str(row.get("quote_no") or "").strip()
        if not qno:
            counts["skip_no_quote_no"] += 1
            continue
        dup = await db.quotes.find_one(tenancy.scope({"quote_no": qno}, "quotes", user), {"_id": 0, "id": 1})
        if dup:
            counts["skip_existing_no"] += 1
            continue
        phone = norm_phone(row.get("phone"))
        ticket_value = float(row.get("ticket_value") or 0)
        name = str(row.get("name") or "").strip()
        location = str(row.get("location") or "").strip()
        customer = f"{name} - {location}" if name and location else (name or location or "Unnamed")
        quote_date = row.get("quote_date") or row.get("visit_date") or ""
        payload = dict(
            quote_no=qno, date=quote_date if row.get("date_ok") else "", customer=customer[:200],
            reference=str(row.get("reference") or ""), phone=phone,
            division=map_division(row.get("requirement")), by_user=str(row.get("attend_person") or ""),
            value=ticket_value,
            remarks=f"Imported from the AF Sheet log ({row.get('source', '')} #{row.get('sl_no', '')}). "
                    f"Ticket value only — no itemized lines in the source. "
                    f"Sheet status: {row.get('status') or '(none)'}. {row.get('remarks') or ''}".strip()[:500],
        )
        if not commit:
            counts["created"] += 1
            continue
        try:
            # The sheet's own number is kept: new quotations are auto-numbered, history keeps what it was issued as.
            token = server.IMPORTED_QUOTE_NO.set(qno)
            try:
                saved = await create_quote(QuoteCreate(**payload), user=user)
            finally:
                server.IMPORTED_QUOTE_NO.reset(token)
            qid = saved["id"] if isinstance(saved, dict) else saved.id
            if ticket_value:
                await create_line(QuoteLineCreate(
                    quote_id=qid, qty=1, rate=ticket_value,
                    description="Imported from AF Sheet log — summary amount, no itemized products in source.",
                ), user=user)
            counts["created"] += 1
        except Exception as e:  # noqa: BLE001 — same reasoning as import_visitors
            counts["error"] += 1
            print(f"    quote error ({qno}): {_err_text(e)}")
    return counts


async def main(args) -> None:
    mongo_url, db_name = os.environ.get("MONGO_URL", ""), os.environ.get("DB_NAME", "")
    if not mongo_url or not db_name:
        print("MONGO_URL and DB_NAME must be set (environment or backend/.env).")
        return
    client = AsyncIOMotorClient(mongo_url, serverSelectionTimeoutMS=20000)
    server.db = client[db_name]
    await client.admin.command("ping")

    admin = await server.db.users.find_one({"role": "admin"}, {"_id": 0})
    if not admin:
        print("No admin user found in this database — cannot determine tenant_id. Aborting.")
        return
    print(f"Acting as admin user {admin.get('username')!r}, tenant_id={admin.get('tenant_id')!r}.")
    print("DRY RUN — nothing will be written.\n" if not args.commit else "COMMIT — writing real records.\n")

    visitors = json.loads(Path(args.visitors).read_text()) if args.visitors else []
    quotes = json.loads(Path(args.quotes).read_text()) if args.quotes else []

    if visitors:
        print(f"Visitors/leads: {len(visitors)} rows from the sheet.")
        vc = await import_visitors(server.db, admin, visitors, args.commit)
        print(f"  {vc}\n")
    if quotes:
        print(f"Quotations: {len(quotes)} rows from the sheet.")
        qc = await import_quotes(server.db, admin, quotes, args.commit)
        print(f"  {qc}\n")

    if not args.commit:
        print("This was a dry run. Re-run with --commit to actually create these records.")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--visitors", help="Path to visitors.json (Visitors-tab rows).")
    p.add_argument("--quotes", help="Path to quotes.json (MF-Quotes-tab rows).")
    p.add_argument("--commit", action="store_true", help="Actually write records (default: dry run).")
    asyncio.run(main(p.parse_args()))
