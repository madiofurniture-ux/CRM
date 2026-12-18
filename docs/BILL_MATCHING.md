# Bill matching

**Where:** Money → Bill Matching (`/finance/matching`). Needs the Cashbook permission, company-wide.
**Code:** `backend/bill_matching.py` (pure rules), routes in `backend/server.py` ("BILL MATCHING"),
`frontend/src/pages/BillMatching.jsx`, `frontend/src/lib/billMatching.js`. Tests: `backend/tests/test_bill_matching.py`.

## What it checks

Vendor side, on committed purchase orders (Issued or Received):

| Check | Flagged when |
|---|---|
| Bill more than PO | the vendor's bills on a PO add up to more than the PO value |
| Billed, not received | billed for more than the goods received so far |
| Received, no bill | goods received 7 days ago or more and no vendor bill recorded |
| Paid more than PO | vendor payments (and, for cash viewers, Cashbook cash outs) add up to more than the PO |
| Same bill twice | one vendor bill number on two POs, or the same supplier bill number twice in Tally |
| Same payment twice | same PO, amount and day, or the same payment reference for one vendor |
| Tally bill without a PO | a Tally purchase voucher that no PO carries; suggests up to 3 POs of the same vendor whose unbilled value is within 2% and dated within 60 days |

Customer side, on receipts in the payments ledger (only for users who can also see receipts):

| Check | Flagged when |
|---|---|
| Receipt not linked | a receipt with no sales order or invoice; suggests the customer's open orders, closest balance first |
| Paid more than order | receipts less refunds on an order add up to more than the order value |
| Same receipt twice | same UTR, or same customer, amount, day and mode |

Bills come from vendor bills on POs, attached vendor invoices and Tally purchase vouchers, counted once per bill
number. Amounts within ₹1 or 0.5% (whichever is larger) count as matching. Tally bills, payments and receipts are
read for the last 180 days by default (`?days=`, 7 to 3650).

## What a person does with a flag

Nothing here changes a bill, a payment or an order. For each flag a user with Cashbook edit can:

- mark it **Checked, fine** or **Being fixed**, with an optional note (`POST /finance/matching/review`);
- **open it again**;
- for a Tally bill without a PO, **Link** it to one of the suggested POs (`POST /finance/matching/tally-link`). This
  only stores which PO the Tally bill belongs to; it has no money effect, and a later Tally sync keeps it.

A review holds only while the figures stay the same: if an amount or a linked record changes, the flag opens again.
Every review and link is written to the audit log.

## Who sees what

- Landing prices and cash parts stay with the administrator and the promoters (`view_cash`), as the owner asked on
  Dec 16 2026. Without it, POs with a cash part are left out entirely (not even counted), and cash payments, cash
  receipts and Cashbook cash outs are not read. A user without `view_cash` cannot review or link a cash-part PO's
  flag either (404).
- Supplier names follow the existing rule: without supplier-name access the vendor code is shown.

## How Salesforce and Dynamics do it

- **Dynamics 365** (Business Central, Finance) does three-way matching: PO, product receipt and vendor invoice must
  agree within a price and quantity tolerance before the invoice can be posted; mismatches wait in a review list.
- **Salesforce** has no payables module and leaves matching to the connected ERP.
- MADIO's bills are already written by the time they reach the CRM (goods receipts, attached invoices, Tally copies),
  so this reads them after the fact and lists mismatches for review, like Dynamics' review list, without blocking a
  posting.

## Left for later

- Relinking a receipt to an order from this screen (receipts have no edit route, and a relink changes the order's
  paid balance and sales incentives).
- Reading bills and payment proofs straight from WhatsApp documents (the document inbox in the operations plan).
