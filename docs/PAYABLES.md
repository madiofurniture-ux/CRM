# Creditors (what MADIO owes vendors)

On the **Outstanding** page, under Receivables ageing, **Creditors: what we
owe vendors** shows each vendor's balance by age, and a **Statement** button
on each vendor opens their account the way Tally prints a creditor's ledger.
It is the other side of Receivables ageing and the customer statement, and
replaces Tally's Sundry Creditors / Bills Payable view for purchases made in
the CRM.

## Creditors ageing

For each vendor:

| Column | Meaning |
|---|---|
| 0–30, 31–60, 61–90, Over 90 days | What is still to pay on billed purchases, by days since the vendor's bill. |
| Owed | The sum of those buckets. |
| Not billed | What is still to pay on purchases whose goods aren't in yet (on order, not owed yet). |
| Advances | Money paid on purchases not billed yet, plus anything paid over a bill. |

**As of** shows the balances as they stood at the end of that day: purchases ordered and payments made later are left out, and a bill dated later isn't counted as billed yet. The totals row adds every vendor. All sums
are in whole paise, so the buckets add up exactly to the total.

## Vendor statement

Opening balance, then each billed purchase (in **Bill**: what MADIO owes) and
each payment (in **Paid**), in date order with a running balance, then the
closing balance, saying whether it's owed to the vendor or paid to them in
advance. The period defaults to the current financial year. **Print / Save
PDF** prints it on the company letterhead, ready to agree the balance with the
vendor.

## What counts

Nothing is counted twice:

| Record | Rule |
|---|---|
| Purchase order | Issued or Received (Draft and Cancelled are not owed). Its value is what it costs to pay off: the vendor's bill with GST plus any cash part. |
| Vendor order | Confirmed onwards, at its final total. One linked to an issued or received PO is counted once, on the PO (the same rule as job costing), and its payments count against that PO. Quoted and Cancelled are left out. |
| Billed | A PO that is Received or has a vendor bill (from goods receipt), aged from its first bill date (a received PO with no bill, from its date); a vendor order that is Delivered or Installed, aged from its delivered date. |
| Payment | Vendor payments against the PO that aren't cancelled; approved Cashbook payments naming the PO (not the wallet side of a vendor payment or of a vendor-order payment, which count from their own record); payments on the vendor order. |

An unbilled purchase adds nothing to the statement until it is billed, so
money paid on it shows as an advance, as Tally shows an advance against a
creditor.

## Who sees what

- Needs **view on Cashbook with access to everyone's records** (the same as
  recording a vendor payment), because it totals the company's purchases.
  For anyone else the section doesn't show.
- **Vendor names** follow the supplier-name rule: without "See supplier
  names" a vendor is shown by its code, and the statement leaves out its
  GSTIN and phone.
- **Privacy mode** (on by default) leaves out vendor orders and POs linked to
  one, because their payments include the direct-settlement leg; the screen
  says how many purchases are left out. Unlock privacy mode to include them.
- **Cash part:** without "Can see landing price", a PO with a cash part is
  left out (its value would show the cash part) and counted as left out.

## Not included yet

Invoices loaded without a PO (material receipts) and purchases kept only in
Tally are not in these figures; Tally's own supplier balances are still on the
Tally page (`/finance/tally`). Vendor credit notes and purchase returns are a
later stage.

## How the big systems do it

- **Dynamics 365 Finance:** the Vendor aging report (open vendor balances in
  age buckets, by invoice or due date) and the vendor account statement
  (opening, invoices, payments, running balance). This follows that shape.
- **Salesforce:** no accounts-payable module of its own; bills and vendor
  payments are left to partner apps and the accounting system.
- **Tally:** Sundry Creditors with bill-wise details (Bills Payable) and a
  ledger per supplier. The statement reads the same way.

API: `GET /api/finance/payables?as_of=&mask_other=`,
`GET /api/finance/vendor-statement?vendor_id=&start=&end=&mask_other=`.
Logic: `backend/payables.py` (statement totals reuse
`backend/customer_statement.py`). Tests: `backend/tests/test_payables.py`,
`frontend/src/components/finance/PayablesAgeing.test.jsx`.

## Paying a vendor against a purchase order (Purchase Orders → Payments)

Open a purchase order and press **Payments** (needs Cashbook view). The dialog shows what is payable, what has been
paid and the balance, with every vendor payment recorded against the PO.

- **Record a payment** (Cashbook create): amount, date, paid by (Bank, UPI, Cheque), advance / part / balance (or let
  the CRM work it out), UTR or cheque number, and optionally the CRM wallet it went out of (that wallet's balance
  moves; a wallet that follows Tally is paid in Tally). Only an Issued or Received PO takes payments, and never more
  than the balance. The same press twice records once.
- **Cancel** (Cashbook approve) undoes a payment recorded by mistake and gives its wallet the money back. One already
  sent to Tally is cancelled in Tally too.
- **Landing prices and cash** (owner, Dec 16 2026): only the admin and promoters (view_cash) see or record cash. For
  everyone else the payable, paid and balance are the vendor's bill alone, cash payments are left out, Cash and Other
  are not offered (the server refuses them), the "only ₹X is still payable" message uses the bill's balance, and a
  cash payment can't be cancelled.
- **Supplier names** stay behind "See supplier names": the payment rows carry no vendor name without it.

How others do it: Salesforce has no vendor payments of its own (it leaves them to the ERP behind it); Dynamics 365
Business Central records payments in a payment journal and applies them to the purchase invoice, with a "remaining
amount" on the vendor ledger. MADIO borrows the apply-to-document idea (each payment sits on its PO, with the balance
beside it) without a separate journal screen.
