"""Bill and payment matching (docs/BILL_MATCHING.md).

Checks the money records MADIO already keeps against each other and lists what does not agree, so accounts can fix
it before it reaches Tally or a vendor's ledger:

Vendor side (committed purchase orders, Issued or Received):
  bill_over_po          the vendor's bills on a PO add up to more than the PO
  billed_not_received   billed for more than the goods received so far
  received_no_bill      goods received a week ago or more and no bill recorded
  paid_over_po          paid more than the PO
  duplicate_bill        one vendor bill number on two purchase orders, or twice in Tally
  duplicate_payment     the same vendor payment entered twice (same PO, amount and day, or the same reference)
  tally_bill_no_po      a purchase bill in Tally that no purchase order carries, with the likely POs

Customer side (receipts in the `payments` ledger):
  receipt_no_order      a receipt not linked to a sales order or invoice, with the customer's open orders
  paid_over_order       more received on an order than its value
  duplicate_receipt     the same receipt entered twice (same UTR, or same customer, amount, day and mode)

Dynamics 365 (Business Central and Finance) does this as three-way matching: the PO, the product receipt and the
vendor invoice must agree within a tolerance before the invoice can be posted, and unmatched lines wait in a review
list. Salesforce has no payables module and leaves it to the ERP. MADIO's bills are already written by the time they
reach the CRM (goods receipts, attached vendor invoices, Tally copies), so this reads them after the fact and lists
mismatches for a person to review; it never changes a bill, payment or order by itself.

Cash stays with the administrator and the promoters (owner, Dec 16 2026): without `show_cash`, a purchase order with
a cash part is left out (the route does not even return how many), and cash payments, cash receipts and Cashbook wallet payments are not
read at all. Pure rules here; the routes are in server.py ("BILL MATCHING").
"""
from __future__ import annotations

import hashlib
import re
from datetime import date, timedelta
from typing import Iterable, Optional

import lifecycle as lc
import payment_split as psplit
from customer_statement import _day, paise, rupees

PO_COMMITTED = ("Issued", "Received")
RECEIVED_GRACE_DAYS = 7          # goods in for this long with no bill is flagged
SUGGEST_PCT = 2.0                # a Tally bill within 2% of a PO's value ...
SUGGEST_DAYS = 60                # ... and dated within 60 days of it is suggested

CHECKS = [
    {"id": "bill_over_po", "side": "vendor", "label": "Bills more than the PO",
     "help": "The vendor's bills on this purchase order add up to more than the order."},
    {"id": "billed_not_received", "side": "vendor", "label": "Billed before received",
     "help": "Billed for more than the goods received so far."},
    {"id": "received_no_bill", "side": "vendor", "label": "Received, no bill",
     "help": f"Goods received {RECEIVED_GRACE_DAYS} days ago or more with no vendor bill recorded."},
    {"id": "paid_over_po", "side": "vendor", "label": "Paid more than the PO",
     "help": "Payments on this purchase order add up to more than the order."},
    {"id": "duplicate_bill", "side": "vendor", "label": "Same bill twice",
     "help": "One vendor bill number on two purchase orders, or entered twice in Tally."},
    {"id": "duplicate_payment", "side": "vendor", "label": "Vendor payment twice",
     "help": "Two payments with the same amount on the same day for one PO, or the same reference number."},
    {"id": "tally_bill_no_po", "side": "vendor", "label": "Tally bill without a PO",
     "help": "A purchase bill in Tally that no purchase order carries. Link it to the right PO."},
    {"id": "receipt_no_order", "side": "customer", "label": "Receipt without an order",
     "help": "A customer receipt not linked to a sales order or invoice."},
    {"id": "paid_over_order", "side": "customer", "label": "Received more than the order",
     "help": "More received on this sales order than its value."},
    {"id": "duplicate_receipt", "side": "customer", "label": "Same receipt twice",
     "help": "Two receipts with the same UTR, or the same customer, amount, day and mode."},
]
CHECK_IDS = {c["id"] for c in CHECKS}


def tolerance(value_paise: int) -> int:
    """₹1 or 0.5% of the value, whichever is more (Dynamics' price and total tolerance, one figure for MADIO)."""
    return max(100, abs(int(value_paise)) // 200)


def bill_no(v) -> str:
    """A bill or reference number compared loosely: case, spaces and punctuation ignored ("INV-0042" = "inv 0042")."""
    return re.sub(r"[^0-9a-z]", "", str(v or "").lower())


def fingerprint(*parts) -> str:
    """Changes when the figures behind a flag change, so a reviewed flag opens again if the numbers move."""
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:12]


def _date(v) -> Optional[date]:
    s = _day(v)
    try:
        return date.fromisoformat(s) if s else None
    except ValueError:
        return None


def received_value(po: dict) -> int:
    """What the goods received so far are worth at the PO's rates, tax included (charge lines count in full)."""
    lines = po.get("line_items") or []
    got = list(po.get("received_qty") or [])
    got += [0.0] * (len(lines) - len(got))
    if po.get("status") == "Received":
        rows = lines
    else:
        rows = [ln if ln.get("is_charge") else {**ln, "qty": got[i]} for i, ln in enumerate(lines)]
    return paise(lc.po_totals(rows)["grand_total"])


def _flag(check: str, side: str, key_ids: Iterable[str], *, title: str, detail: str, amount: int = 0,
          party_id: str = "", party_name: str = "", ref: str = "", ref_id: str = "", day: str = "",
          records: Optional[list] = None, suggestions: Optional[list] = None, fp: Iterable = ()) -> dict:
    ids = sorted(str(i) for i in key_ids if i)
    return {"key": f"{check}:{','.join(ids)}", "check": check, "side": side, "title": title, "detail": detail,
            "amount": rupees(amount), "party_id": party_id or "", "party_name": party_name or "", "ref": ref or "",
            "ref_id": ref_id or "", "date": day or "", "records": records or [], "suggestions": suggestions or [],
            "fingerprint": fingerprint(*fp)}


def _inr(p: int) -> str:
    return psplit.inr(rupees(p))


# ------------------------------------------------------------------ vendor side
def vendor_checks(pos: Iterable[dict], bills: Iterable[dict], invoices: Iterable[dict], tally: Iterable[dict],
                  vendor_payments: Iterable[dict], cash_outs: Iterable[dict], received_on: dict, today: date, *,
                  show_cash: bool, since: Optional[date] = None) -> dict:
    """Flags on purchase orders, vendor bills, Tally purchase bills and vendor payments. Returns {"flags", "hidden"}.

    `received_on` maps a PO id to the first day goods came in on it. `since` limits the Tally bills and payments
    looked at to those dated on or after it (purchase orders are all read)."""
    flags: list = []
    hidden = 0
    pos = [p for p in pos or [] if p.get("id") and p.get("status") in PO_COMMITTED]
    shown = []
    for p in pos:
        if paise(p.get("cash_part")) > 0 and not show_cash:
            hidden += 1
            continue
        shown.append(p)
    po_by_id = {p["id"]: p for p in shown}

    # Each PO's bills, one per bill number: the vendor's own figure (an attached invoice) wins over the bill the CRM
    # wrote from a goods receipt with that number, and a Tally copy of the same bill is not counted again.
    po_bills: dict = {}
    for b in bills or []:
        pid = b.get("purchase_order_id")
        if pid in po_by_id:
            po_bills.setdefault(pid, {})[bill_no(b.get("vendor_invoice_no")) or b.get("id")] = {
                "no": b.get("vendor_invoice_no") or "", "total": paise(b.get("total")), "date": _day(b.get("date")),
                "id": b.get("id") or "", "kind": "vendor_bill"}
    for inv in invoices or []:
        pid = inv.get("po_id")
        if pid in po_by_id and inv.get("status", "attached") == "attached":
            po_bills.setdefault(pid, {})[bill_no(inv.get("invoice_no")) or inv.get("id")] = {
                "no": inv.get("invoice_no") or "", "total": paise(inv.get("grand_total")), "date": _day(inv.get("date")),
                "id": inv.get("id") or "", "kind": "po_invoice"}
    bill_po = {b.get("id"): b.get("purchase_order_id") for b in bills or [] if b.get("id")}
    tally = [t for t in tally or [] if not t.get("cancelled")]
    for t in tally:
        pid = t.get("matched_po_id") or bill_po.get(t.get("crm_vendor_bill_id") or "")
        if pid in po_by_id:
            no = bill_no(t.get("supplier_ref") or t.get("voucher_no"))
            po_bills.setdefault(pid, {}).setdefault(no or t.get("id"), {
                "no": t.get("supplier_ref") or t.get("voucher_no") or "", "total": paise(t.get("total")),
                "date": _day(t.get("date")), "id": t.get("id") or "", "kind": "tally_purchase"})

    pays_by_po: dict = {}
    for v in vendor_payments or []:
        if v.get("status") == "Cancelled" or v.get("purchase_order_id") not in po_by_id:
            continue
        if psplit.leg_of(v.get("mode")) == "cash" and not show_cash:
            continue
        pays_by_po.setdefault(v["purchase_order_id"], []).append(v)
    cash_by_po: dict = {}
    if show_cash:
        for c in cash_outs or []:
            if (c.get("purchase_order_id") in po_by_id and c.get("status") == "Approved"
                    and c.get("type", "CASH_OUT") == "CASH_OUT" and not c.get("vendor_payment_id")
                    and not c.get("manufacturer_order_id")):
                cash_by_po.setdefault(c["purchase_order_id"], []).append(c)

    billed_by_po: dict = {}
    for p in shown:
        pid, no = p["id"], p.get("po_no") or ""
        value = paise(p.get("grand_total")) + (paise(p.get("cash_part")) if show_cash else 0)
        tol = tolerance(value)
        pb = list((po_bills.get(pid) or {}).values())
        billed = sum(b["total"] for b in pb)
        billed_by_po[pid] = billed
        got = received_value(p)
        common = {"party_id": p.get("vendor_id") or "", "party_name": p.get("vendor_name") or "", "ref": no,
                  "ref_id": pid}
        recs = [{"kind": "purchase_order", "id": pid, "label": no}] + \
            [{"kind": b["kind"], "id": b["id"], "label": f"Bill {b['no']}" if b["no"] else "Bill"} for b in pb]
        if billed > value + tol:
            flags.append(_flag("bill_over_po", "vendor", [pid], **common, day=_day(p.get("date")),
                               amount=billed - value, records=recs, fp=(billed, value),
                               title=f"{no}: bills {_inr(billed)} against an order of {_inr(value)}",
                               detail=f"The vendor has billed {_inr(billed - value)} more than the purchase order. "
                                      "Check the bill's rates and quantities against the PO."))
        if billed > got + tolerance(got) and billed > 0:
            flags.append(_flag("billed_not_received", "vendor", [pid], **common, day=_day(p.get("date")),
                               amount=billed - got, records=recs, fp=(billed, got),
                               title=f"{no}: billed {_inr(billed)}, received {_inr(got)}",
                               detail="Billed for goods that are not received yet. Hold payment on the difference "
                                      "until the goods come in, or record the receipt."))
        first_in = _date(received_on.get(pid))
        if got > tolerance(0) and not pb and first_in and (today - first_in).days >= RECEIVED_GRACE_DAYS:
            flags.append(_flag("received_no_bill", "vendor", [pid], **common, day=first_in.isoformat(), amount=got,
                               records=recs[:1], fp=(got,),
                               title=f"{no}: {_inr(got)} received {(today - first_in).days} days ago, no bill",
                               detail="Goods are in but no vendor bill is recorded on this PO. Ask the vendor for the "
                                      "bill, or attach it if it has come."))
        pays = pays_by_po.get(pid, [])
        cash = cash_by_po.get(pid, [])
        paid = sum(paise(v.get("amount")) for v in pays) + sum(paise(c.get("amount")) for c in cash)
        if paid > value + tol:
            flags.append(_flag("paid_over_po", "vendor", [pid], **common, day=_day(p.get("date")),
                               amount=paid - value, fp=(paid, value),
                               records=recs[:1] + [{"kind": "vendor_payment", "id": v.get("id") or "",
                                                    "label": f"{_inr(paise(v.get('amount')))} on {_day(v.get('date'))}"}
                                                   for v in pays],
                               title=f"{no}: paid {_inr(paid)} against an order of {_inr(value)}",
                               detail=f"{_inr(paid - value)} more paid than the order. Check for a payment entered twice "
                                      "or one booked to the wrong PO."))
        seen: dict = {}
        for v in sorted(pays, key=lambda x: (_day(x.get("date")), x.get("id") or "")):
            if since and (_date(v.get("date")) or today) < since:
                continue
            k = (paise(v.get("amount")), _day(v.get("date")))
            if k[0] > 0 and k in seen:
                a = seen[k]
                flags.append(_flag("duplicate_payment", "vendor", [a.get("id"), v.get("id")], **common, day=k[1],
                                   amount=k[0], fp=k,
                                   records=[{"kind": "vendor_payment", "id": x.get("id") or "",
                                             "label": f"{_inr(k[0])} by {x.get('mode') or 'Other'}"
                                                      + (f", ref {x['reference_no']}" if x.get("reference_no") else "")}
                                            for x in (a, v)],
                                   title=f"{no}: two payments of {_inr(k[0])} on {k[1]}",
                                   detail="Two payments with the same amount on the same day. If only one was made, "
                                          "cancel the other."))
            else:
                seen[k] = v

    # The same reference number on two vendor payments of one vendor (any PO).
    by_ref: dict = {}
    for pid, pays in pays_by_po.items():
        for v in pays:
            r = bill_no(v.get("reference_no"))
            if r and len(r) >= 4 and not (since and (_date(v.get("date")) or today) < since):
                by_ref.setdefault((po_by_id[pid].get("vendor_id") or "", r), []).append(v)
    for (vid, _r), group in by_ref.items():
        flagged_above = (len({v.get("purchase_order_id") for v in group}) == 1
                         and len({(paise(v.get("amount")), _day(v.get("date"))) for v in group}) == 1)
        if len(group) < 2 or flagged_above:
            continue                       # one PO, same amount and day: already flagged above
        first = po_by_id[group[0]["purchase_order_id"]]
        flags.append(_flag("duplicate_payment", "vendor", [v.get("id") for v in group], party_id=vid,
                           party_name=first.get("vendor_name") or "", ref=group[0].get("reference_no") or "",
                           ref_id=first["id"], day=_day(group[0].get("date")),
                           amount=sum(paise(v.get("amount")) for v in group),
                           fp=tuple(sorted(paise(v.get("amount")) for v in group)),
                           records=[{"kind": "vendor_payment", "id": v.get("id") or "",
                                     "label": f"{_inr(paise(v.get('amount')))} on {po_by_id[v['purchase_order_id']].get('po_no') or ''}"}
                                    for v in group],
                           title=f"Payment reference {group[0].get('reference_no')} used {len(group)} times",
                           detail="One bank reference on more than one vendor payment. A transfer is paid once, so "
                                  "check which entry is right."))

    # One vendor bill number on two POs (CRM bills and attached invoices), or twice in Tally.
    on_pos: dict = {}
    for pid, bmap in po_bills.items():
        vid = po_by_id[pid].get("vendor_id") or ""
        for k, b in bmap.items():
            if vid and b["no"] and bill_no(b["no"]) == k:
                on_pos.setdefault((vid, k), {})[pid] = b
    for (vid, k), group in on_pos.items():
        if len(group) < 2:
            continue
        first = po_by_id[sorted(group)[0]]
        flags.append(_flag("duplicate_bill", "vendor", list(group), party_id=vid,
                           party_name=first.get("vendor_name") or "", ref=next(iter(group.values()))["no"],
                           ref_id=first["id"], day=min(b["date"] for b in group.values() if b["date"]) if any(
                               b["date"] for b in group.values()) else "",
                           amount=sum(b["total"] for b in group.values()), fp=tuple(sorted(group)),
                           records=[{"kind": "purchase_order", "id": pid, "label": po_by_id[pid].get("po_no") or ""}
                                    for pid in sorted(group)],
                           title=f"Bill {next(iter(group.values()))['no']} is on {len(group)} purchase orders",
                           detail="The same vendor bill number is recorded on more than one PO. A bill is paid once; "
                                  "remove it from the wrong PO."))
    in_tally: dict = {}
    for t in tally:
        if since and (_date(t.get("date")) or today) < since:
            continue
        k = bill_no(t.get("supplier_ref"))
        if k and t.get("vendor_id"):
            in_tally.setdefault((t["vendor_id"], k), []).append(t)
    for (vid, k), group in in_tally.items():
        if len(group) < 2:
            continue
        flags.append(_flag("duplicate_bill", "vendor", [t.get("id") for t in group], party_id=vid,
                           party_name=group[0].get("party") or "", ref=group[0].get("supplier_ref") or "",
                           day=_day(group[0].get("date")), amount=sum(paise(t.get("total")) for t in group),
                           fp=tuple(sorted(paise(t.get("total")) for t in group)),
                           records=[{"kind": "tally_purchase", "id": t.get("id") or "",
                                     "label": f"Tally voucher {t.get('voucher_no') or ''}"} for t in group],
                           title=f"Bill {group[0].get('supplier_ref')} is in Tally {len(group)} times",
                           detail="The vendor's bill number appears on more than one Tally purchase voucher. Cancel "
                                  "the extra voucher in Tally."))

    # Tally purchase bills no PO carries, with the POs they most likely belong to.
    crm_nos: dict = {}
    for pid, bmap in po_bills.items():
        vid = po_by_id[pid].get("vendor_id") or ""
        for k, b in bmap.items():
            if b["kind"] != "tally_purchase" and k:
                crm_nos.setdefault((vid, k), pid)
    for t in tally:
        if t.get("matched_po_id") or t.get("crm_vendor_bill_id"):
            continue
        day = _date(t.get("date"))
        if since and (day or today) < since:
            continue
        total = paise(t.get("total"))
        vid = t.get("vendor_id") or ""
        sugg = []
        same_no = crm_nos.get((vid, bill_no(t.get("supplier_ref")))) if t.get("supplier_ref") else None
        if same_no:
            p = po_by_id[same_no]
            sugg.append({"po_id": same_no, "po_no": p.get("po_no") or "", "date": _day(p.get("date")),
                         "total": rupees(paise(p.get("grand_total"))), "reason": "Same bill number on this PO"})
        elif vid:
            for p in shown:
                if p.get("vendor_id") != vid:
                    continue
                v = paise(p.get("grand_total"))
                left = v - billed_by_po.get(p["id"], 0)       # what is still to be billed on it
                pday = _date(p.get("date"))
                if left <= tolerance(v) or abs(left - total) * 100 > left * SUGGEST_PCT:
                    continue
                if day and pday and abs((day - pday).days) > SUGGEST_DAYS:
                    continue
                sugg.append({"po_id": p["id"], "po_no": p.get("po_no") or "", "date": _day(p.get("date")),
                             "total": rupees(v), "unbilled": rupees(left),
                             "reason": "Same vendor, unbilled value within 2%"})
            sugg.sort(key=lambda s: abs(paise(s["unbilled"]) - total))
            sugg = sugg[:3]
        label = t.get("supplier_ref") or t.get("voucher_no") or ""
        flags.append(_flag("tally_bill_no_po", "vendor", [t.get("id")], party_id=vid,
                           party_name=t.get("party") or "", ref=label, ref_id=t.get("id") or "",
                           day=_day(t.get("date")), amount=total, suggestions=sugg, fp=(total,),
                           records=[{"kind": "tally_purchase", "id": t.get("id") or "",
                                     "label": f"Tally voucher {t.get('voucher_no') or ''}"}],
                           title=f"Tally bill {label} for {_inr(total)} has no purchase order",
                           detail=("This bill looks like the one on " + sugg[0]["po_no"] + ". Link it so the PO "
                                   "shows it as billed.") if sugg else
                                  ("No purchase order matches it. Check whether the purchase was ordered outside the "
                                   "CRM." if vid else "The Tally party is not matched to a CRM vendor yet.")))
    return {"flags": flags, "hidden": hidden}


# ---------------------------------------------------------------- customer side
def _balance(sale: dict) -> int:
    """What is still due on a sales order, in paise."""
    if sale.get("balance") not in (None, ""):
        return paise(sale.get("balance"))
    return paise(sale.get("value")) - paise(sale.get("paid"))


def customer_checks(payments: Iterable[dict], sales: Iterable[dict], invoices: Iterable[dict], today: date, *,
                    show_cash: bool, since: Optional[date] = None) -> dict:
    """Flags on customer receipts and sales orders. Returns {"flags", "hidden"}; cash receipts are not read without
    `show_cash` (they are not counted as hidden either: who may not see cash is not told how much there is)."""
    flags: list = []
    sale_by_id = {s["id"]: s for s in sales or [] if s.get("id")}
    inv_sale = {i["id"]: i.get("sale_id") or "" for i in invoices or [] if i.get("id")}
    pays = [p for p in payments or [] if p.get("id") and (show_cash or psplit.leg_of(p.get("mode")) != "cash")]

    def label(p: dict) -> str:
        return p.get("payment_id") or p.get("utr") or (p.get("id") or "")[:8]

    received: dict = {}
    by_cust_open: dict = {}
    for s in sale_by_id.values():
        if str(s.get("status") or "").upper() not in ("PAID", "CANCELLED", "LOST"):
            by_cust_open.setdefault(s.get("customer_id") or "", []).append(s)
    for p in pays:
        sid = p.get("against_sale_id") or inv_sale.get(p.get("against_invoice_id") or "") or ""
        amt = paise(p.get("amount"))
        direction = p.get("direction") or "In"
        if sid:
            received[sid] = received.get(sid, 0) + (amt if direction == "In" else -amt)
            continue
        if direction != "In" or amt <= 0:
            continue
        if since and (_date(p.get("date")) or today) < since:
            continue
        opens = sorted(by_cust_open.get(p.get("customer_id") or "", []), key=lambda s: abs(_balance(s) - amt))
        sugg = [{"sale_id": s["id"], "sale_no": s.get("sale_no") or "", "date": _day(s.get("date")),
                 "value": rupees(paise(s.get("value"))), "balance": rupees(_balance(s))} for s in opens[:3]]
        flags.append(_flag("receipt_no_order", "customer", [p["id"]], party_id=p.get("customer_id") or "",
                           party_name=(opens[0].get("customer") if opens else "") or p.get("customer_name") or "",
                           ref=label(p), ref_id=p["id"], day=_day(p.get("date")), amount=amt, suggestions=sugg,
                           fp=(amt,), records=[{"kind": "payment", "id": p["id"],
                                                "label": f"{_inr(amt)} by {p.get('mode') or 'Other'}"}],
                           title=f"Receipt {label(p)} of {_inr(amt)} is not on any order",
                           detail=("The customer has open orders; record the next receipt against the order, and "
                                   "ask accounts to move this one if it belongs to " + sugg[0]["sale_no"] + ".")
                                  if sugg else "The customer has no open order. It may be an advance; note it as one "
                                               "when the order is made."))
    for sid, got in received.items():
        s = sale_by_id.get(sid)
        if not s:
            continue
        value = paise(s.get("value"))
        if value > 0 and got > value + tolerance(value):
            flags.append(_flag("paid_over_order", "customer", [sid], party_id=s.get("customer_id") or "",
                               party_name=s.get("customer") or "", ref=s.get("sale_no") or "", ref_id=sid,
                               day=_day(s.get("date")), amount=got - value, fp=(got, value),
                               records=[{"kind": "sale", "id": sid, "label": s.get("sale_no") or ""}],
                               title=f"{s.get('sale_no') or 'Order'}: received {_inr(got)} on an order of {_inr(value)}",
                               detail=f"{_inr(got - value)} more received than the order's value. Check for a receipt "
                                      "entered twice, or refund or carry the extra to the customer's next order."))

    recent = [p for p in pays if (p.get("direction") or "In") == "In" and paise(p.get("amount")) > 0
              and not (since and (_date(p.get("date")) or today) < since)]
    utr: dict = {}
    same: dict = {}
    for p in recent:
        u = bill_no(p.get("utr"))
        if u and len(u) >= 6:
            utr.setdefault(u, []).append(p)
        same.setdefault((p.get("customer_id") or "", paise(p.get("amount")), _day(p.get("date")),
                         psplit.leg_of(p.get("mode")), p.get("mode") or ""), []).append(p)
    done = set()
    for group in list(utr.values()) + list(same.values()):
        ids = frozenset(p["id"] for p in group)
        if len(ids) < 2 or ids in done:
            continue
        done.add(ids)
        p0 = group[0]
        by_utr = bool(bill_no(p0.get("utr"))) and len({bill_no(p.get("utr")) for p in group}) == 1
        flags.append(_flag("duplicate_receipt", "customer", ids, party_id=p0.get("customer_id") or "",
                           party_name=p0.get("customer_name") or "", ref=label(p0), ref_id=p0["id"],
                           day=_day(p0.get("date")), amount=sum(paise(p.get("amount")) for p in group),
                           fp=tuple(sorted(paise(p.get("amount")) for p in group)),
                           records=[{"kind": "payment", "id": p["id"],
                                     "label": f"{label(p)}: {_inr(paise(p.get('amount')))} on {_day(p.get('date'))}"}
                                    for p in group],
                           title=(f"UTR {p0.get('utr')} is on {len(group)} receipts" if by_utr else
                                  f"{len(group)} receipts of {_inr(paise(p0.get('amount')))} on {_day(p0.get('date'))}"),
                           detail=("One bank transfer is recorded more than once. Keep one receipt and remove the "
                                   "others.") if by_utr else
                                  ("Same customer, amount, day and mode. If only one payment came in, remove the "
                                   "extra receipt.")))
    return {"flags": flags, "hidden": 0}


# ---------------------------------------------------------------- review state
def merge_reviews(flags: list, reviews: Iterable[dict]) -> list:
    """Each flag's review: kept while its figures are the same, dropped (the flag is open again) when they change."""
    by_key = {r.get("key"): r for r in reviews or [] if r.get("key")}
    for f in flags:
        r = by_key.get(f["key"])
        if r and r.get("fingerprint") == f["fingerprint"]:
            f["review"] = {"status": r.get("status") or "", "note": r.get("note") or "", "by": r.get("by") or "",
                           "at": r.get("at") or ""}
        else:
            f["review"] = None
    return flags


def summary(flags: list) -> dict:
    out = {c["id"]: {"open": 0, "fixing": 0, "ok": 0} for c in CHECKS}
    for f in flags:
        st = (f.get("review") or {}).get("status") or "open"
        out.setdefault(f["check"], {"open": 0, "fixing": 0, "ok": 0})
        out[f["check"]][st if st in ("fixing", "ok") else "open"] += 1
    return out


def default_since(today: date, days: int = 180) -> date:
    return today - timedelta(days=max(1, int(days)))
