# Payments against a purchase order

Each purchase order shows what it is worth, what has been paid against it and what is still to pay, with every
payment listed. Purchase Orders → open a PO → the payments box under the project (people with Cashbook view).

## What counts as paid

- **Payments recorded against the PO** (`vendor_payments`): an **advance** before the goods are in, a **part** payment,
  or the **balance**. Paid by bank, UPI, cheque, cash or other, with a reference (UTR, cheque number). One paid from a
  CRM wallet also moves that wallet (the PO is the cost, so the wallet entry is left out of P&L).
- **Cashbook payments that name the PO** (a wallet entry with the PO picked), approved. One awaiting approval is shown
  as "Awaiting approval" and not counted yet.
- The wallet side of a recorded payment is counted once, through the payment (`_po_paid`).

Value is what the PO costs to pay in full: the vendor's bill with GST plus the cash part of a half-billed PO
(`lc.po_payable`). Balance = value − paid. State: **Unpaid**, **Part paid**, **Paid** (within 50 paise).

Before 2026-12-13 the PO showed only wallet entries: a payment recorded by bank or UPI against the PO was left out of
its paid and balance, and there was no way to record one from the PO.

## Record payment

On an Issued or Received PO, **Record payment** (Cashbook create): amount (the balance by default), date, paid by,
kind (advance / part / balance, or worked out: before the goods are received it is an advance, after it a part or the
balance), reference, an optional wallet, remarks. More than the balance is refused. Saving twice records once
(`request_id`). Each payment is queued for Tally as a Payment voucher when the purchase ledgers are set.

**Cancel** (the × on a payment, Cashbook approve) cancels a payment recorded by mistake; its wallet gets the money
back. One already in Tally is cancelled in Tally by the accountant.

## The list

Purchase Orders shows **Received** (how much of the products has arrived, charge lines left out) for every Issued /
Received PO, and **Paid** and **Balance** for people with Cashbook view who also see landing prices
(`GET /purchase-orders/money`, one call for the whole list, in the person's own scope).

## Routes

- `GET /purchase-orders/{id}/payments`: value, paid, pending, balance, `payment_state`, `vendor_payments`, wallet
  `payments` (not the wallet side of a vendor payment), `can_pay`. Cashbook view.
- `POST /purchase-orders/{id}/vendor-payments` (Cashbook create), `POST /vendor-payments/{id}/cancel` (Cashbook approve).
- `GET /purchase-orders/money`: `{money, rows: {po_id: {received_pct, value?, paid?, balance?, payment_state?}}}`.

Code: `server.py` "Purchase orders: what is paid" and "Vendor payments against a purchase order",
`frontend/src/components/purchasing/PoPaymentsPanel.jsx`, `pages/PurchaseOrders.jsx`.
Tests: `backend/tests/test_po_payments.py`, `PoPaymentsPanel.test.jsx`.

## Salesforce and Dynamics 365

- **Dynamics 365 Supply Chain**: a purchase order can carry a **prepayment** (advance), vendor invoices are matched
  to it, and payment journals settle them; the PO and the vendor's balance show what is open. Here the PO itself
  carries its payments (advance, part, balance) and its open balance, which is what MADIO tracks today (most POs have
  no separate vendor invoice in the CRM).
- **Salesforce** has no purchasing or payables module of its own (it comes from AppExchange or an ERP link), so there
  is nothing to copy beyond a related list of payments on the record, which is what the payments box is.
