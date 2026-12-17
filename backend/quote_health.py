"""Deal health, "needed before sales order" and the next step for one quotation (docs/QUOTATIONS.md
"Deal health and readiness"), from the MADIO CRM redesign page (owner, Dec 17 2026).

Salesforce: Path shows key fields and guidance for each stage, and Einstein opportunity scoring (paid) rates the deal.
Dynamics 365: a business process flow lists the fields each stage needs and can block moving on until they are
filled; the sales accelerator shows a next step. Borrowed: the Path guidance and the business-process-flow checklist,
shown as advice here (nothing is blocked; blocking is a per-company workflow setting for later), and a rule-based
health rating with its reasons instead of a paid score.

Pure functions; the route gathers the dates. Nothing here reads prices, costs or cash."""
from __future__ import annotations

from datetime import date
from typing import Optional

QUIET_FAIR = 7          # days without a call, visit, WhatsApp or note before a quote is Fair
QUIET_POOR = 14         # ... and Poor
OLD_POOR = 45           # days since the quotation was raised
MANY_REVISIONS = 3      # revisions that usually mean the price is still being fought over
EXPIRING_DAYS = 3


def _d(v) -> Optional[date]:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def health(quote: dict, *, today: date, last_touch: Optional[date], last_what: str = "") -> dict:
    """Good / Fair / Poor with the reasons, most serious first."""
    raised = _d(quote.get("date")) or _d(quote.get("created_at")) or today
    quiet = (today - (last_touch or raised)).days
    age = (today - raised).days
    revisions = max(int(quote.get("version") or 1) - 1, 0)
    valid = _d(quote.get("valid_until"))
    poor, fair = [], []
    if valid and valid < today:
        poor.append(f"The offer ran out on {valid.isoformat()}")
    if quiet >= QUIET_POOR:
        poor.append(f"No contact for {quiet} days")
    elif quiet >= QUIET_FAIR:
        fair.append(f"No contact for {quiet} days")
    if age >= OLD_POOR:
        poor.append(f"Raised {age} days ago")
    if revisions >= MANY_REVISIONS:
        fair.append(f"Revised {revisions} times")
    if valid and today <= valid and (valid - today).days <= EXPIRING_DAYS:
        fair.append(f"The offer runs out on {valid.isoformat()}")
    level = "Poor" if poor else "Fair" if fair else "Good"
    reasons = poor + fair or [f"In touch {quiet} day{'' if quiet == 1 else 's'} ago" if last_touch else "Raised recently"]
    return {"level": level, "reasons": reasons, "days_quiet": quiet, "last_touch": (last_touch or raised).isoformat(),
            "last_what": last_what or ("Created" if not last_touch else ""), "age_days": age, "revisions": revisions}


def readiness(quote: dict, customer: Optional[dict], *, today: date, lead: Optional[dict] = None) -> list:
    """What a sales order needs, each with done or not and what to do. Advice, not a block."""
    customer = customer or {}
    business = bool(customer.get("company")) or bool(quote.get("gstin"))
    address = customer.get("address") or quote.get("site_address") or (lead or {}).get("location") or ""
    approval = quote.get("approval")
    items = [
        {"id": "customer", "label": "Customer record linked", "done": bool(quote.get("customer_id")),
         "todo": "link the customer record",
         "hint": "Pick or add the customer on the quotation so the order, invoices and payments follow them"},
        {"id": "gstin", "label": "Customer GSTIN" if business else "GSTIN (only for business buyers)",
         "done": bool(quote.get("gstin")) or not business,
         "todo": "add the customer's GSTIN", "hint": "Add the buyer's GSTIN so the invoice can carry it"},
        {"id": "address", "label": "Delivery address", "done": bool(str(address).strip()),
         "todo": "add the delivery address", "hint": "Add the site or delivery address on the customer"},
        {"id": "approval", "label": "Discount approved", "done": approval not in ("pending", "rejected"),
         "todo": "get the discount approved", "hint": "The discount needs approval before this can become an order"},
        {"id": "valid", "label": "Offer still valid",
         "done": not (_d(quote.get("valid_until")) and _d(quote.get("valid_until")) < today),
         "todo": "revise the offer", "hint": "Revise and resend the offer, its validity has passed"},
    ]
    return items


STAGE_TIPS = {
    "new": "Confirm the requirement, sizes and budget, then send the quotation.",
    "qualified": "Send the quotation and book a showroom or site visit to walk them through it.",
    "quoted": "Call within two days to check they got it and note their questions.",
    "negotiation": "Settle the open points, get the discount approved, then ask for the order and the advance.",
}


def next_step(stage: str, health_row: dict, items: list, *, converted: bool) -> dict:
    """One plain next step and the stage's tip (Salesforce Path guidance)."""
    s = str(stage or "").lower()
    tip = next((t for k, t in STAGE_TIPS.items() if k in s), "")
    if converted:
        return {"text": "Won: follow the order for vendor orders, payments, delivery and the architect's share.", "tip": ""}
    if "lost" in s:
        return {"text": "", "tip": ""}
    missing = [i for i in items if not i["done"]]
    if any(i["id"] == "valid" for i in missing):
        text = "The offer has run out: revise and resend it, or mark it Lost with the reason."
    elif health_row["days_quiet"] >= QUIET_FAIR:
        text = f"Call the customer today, it has been {health_row['days_quiet']} days."
    elif "negot" in s and missing:
        text = f"Before the order: {missing[0]['todo']}."
    elif "negot" in s:
        text = "Everything an order needs is in. Ask for the order and the advance."
    else:
        text = tip or "Call and agree the next step."
    return {"text": text, "tip": tip}
