# Finance: money requests, wallets, lineage and P&L

One ledger of money actually spent (Cashbook wallets), one way to ask for
money (Money Requests), and one set of P&L numbers everyone reads: Deal P&L,
Company P&L and Project P&L all use the same rules.

## Money requests (`/money-requests`, inbox at `/approvals`)

Modelled on how MADIO runs petty cash in Cashbook.in:

```
raise ─> Pending review ─(reporting manager, then finance above the limit)─>
Pending transfer ─(finance pays and records the UTR)─> Transferred
                   └─ any approver rejects (reason required) ─> Rejected
the requester can edit or cancel until anyone has acted
```

- **Raise:** title, amount, category, spend date, receipt photo (taken on the
  phone and shrunk before upload), payee name and UPI ID, and what it's for:
  a project, sales order or quotation, or nothing (overhead). Links are
  checked against your company's records and filled in along the chain. For
  example, picking a sales order also records its quotation, lead and
  project, plus the division.
- **Approvers:**
  - **Manager:** first the requester's reporting manager (set "Reports to"
    in Role Manager).
  - **Finance:** at or above the policy limit (default ₹5,000), the finance
    team approves too. Finance means anyone whose role has `approve` on
    Cashbook, plus admins.
  - **No manager:** finance approves directly.
- **Transfer:** finance picks the wallet the money left from, the mode (UPI,
  bank transfer, cash) and the UTR. This posts an Approved cash-out on that
  wallet carrying the request's category, receipt and links, and respects
  the wallet's strict overdraft setting. A request can't be paid twice. The
  CRM records the payout; it doesn't move money through a bank.
- **Who sees what:**
  - **Finance and admins:** every request.
  - **Everyone else:** what they raised, plus what was routed to them as
    manager.
  - **"Assigned to you":** what's waiting on you. **Review next request**
    steps through the queue.
- **Policy** (admin, Policy button): the finance limit, the amount above
  which a receipt is required (default ₹500), and the category list.
- **Approval log:** every raise, approval, rejection, edit, cancellation and
  transfer is logged on the request with who did it and when.

API: `GET/POST /api/money-requests`, `PUT /api/money-requests/{id}`,
`POST /api/money-requests/{id}/approve|reject|cancel|transfer`,
`GET /api/money-requests/summary`, `GET/PUT /api/finance/expense-policy`.
Logic: `backend/expenses.py`. Tests: `backend/tests/test_money_requests.py`.

## Customer statement

A customer's statement of account (opening balance, orders, invoices, credit
notes, receipts and refunds with a running balance, closing balance), from
the **Statement** button on the customer page: `docs/CUSTOMER_STATEMENT.md`.

## Creditors

What MADIO owes each vendor by age (billed, not billed yet, advances) and a
vendor's statement, on the Outstanding page: `docs/PAYABLES.md`.

## Year end

One financial year's P&L beside the year before, with the change, by
division and overhead category, printable and as CSV, on Profit & Loss →
Year end: `docs/ANNUAL_REPORT.md`.

## Wallets and older ledgers

- **Wallets & Cashbooks** (`/cashbook`) are the wallets: bank accounts, site
  cash and people's floats. Spend dates, project links, the receipt flag, the
  petty cash statement and sending petty cash to Tally: `docs/PETTY_CASH.md`.
- **Petty Cash** is now **read-only history**. Its vouchers still count in
  P&L. New spending goes through money requests.
- The hidden `wallets` mirror (`api_wallets.py`) is still written by Petty
  Cash for compatibility, but no screen or P&L reads it.

## Lineage: visitor → profit

```
visitor ─(lead.visitor_id / phone)─> lead ─> quotation ─> sales order
─> project ─> vendor orders & POs ─> expenses ─> customer payments ─> profit
```

**Deal P&L** (`/finance/pnl?sale_id=…`, `project_id`, `quote_id` or
`lead_id`) shows one card per step. Open a card to see its records: quote
versions, vendor orders with their status, every expense with its source,
and receipts. Next to the cards is the deal's statement:

| Line | Rule |
|---|---|
| Revenue | Sales order value, else project contract value, else latest quotation (marked as an estimate) |
| − Vendor orders & POs | Committed only (drafts, quotes and cancelled orders are excluded) |
| **Gross margin** | Revenue − vendor cost (sale value − total PO cost) |
| − Expenses | Approved wallet spend and money-request payouts tagged to the deal (from any wallet) + approved petty cash. Payouts to a vendor order aren't counted twice |
| − Incentives | Approved or paid commission payouts on the deal (the architect's; a rep's is earned on money received and counts in Company P&L) |
| **Net profit** | Gross margin − expenses − incentives |

It also shows cash collected (net of refunds), what's still to collect, paid
to and owed to vendors, and spend awaiting approval (pending entries and open
requests). The **Deals** tab lists every sales order, and every project
without one, with these figures. Projects link here from their detail drawer.

**Company P&L** covers a period (this month, last 90 days, this or last FY,
or custom) and a division: revenue, vendor cost, project expenses, gross
profit, overheads (spend not tied to a deal, by category), salaries,
incentives and net profit, month by month. **Salaries** are paid payroll runs
(gross + bonuses + employer PF/ESI), dated when marked Paid; they are
company-level, so a single-division view leaves them out. Commission
incentives stay on their own line and are not counted again in salaries.

**Project P&L fix:** spend now counts toward a project when the entry itself
is tagged to it (so money-request payouts from any wallet land there) and
includes tagged petty-cash vouchers. Before, both were missing.

**Privacy:** P&L screens are gated like Project P&L (`cashbook:view`). In
privacy mode, spend and every figure computed from it are hidden on the
server until the PIN unlocks them.

API: `GET /api/finance/deal-pnl`, `/api/finance/deals`, `/api/finance/pnl`.
Logic: `backend/finance_lineage.py`. Tests: `backend/tests/test_finance_lineage.py`.

## One incentive per sale
A sales rep earns when the customer's money comes in, not when the deal is won (decided Dec 14, 2026). The month view
of incentives (`GET /analytics/commissions`) adds up each rep's money received in the month at their rule's rate, or
2% when they have no rule of their own. A won deal makes only the referring architect's Earned payout
(`_provision_project_wallet_and_incentives`). Deals won before this change may already carry an Earned rep payout; the
month view skips those sales, so they are not paid twice. Approving a month's row a second time for the same person,
period and division is refused (409), also when two approvals arrive at once. A rep's incentive has no project, so it
counts in Company P&L but not on one deal's P&L. Tests: `backend/tests/test_pnl_tally_overlap_and_incentives.py`.

## Quotations, invoices and payroll

**Quotations.** Discount sign-off only happens through
`POST /quotes/{id}/approve` (admin) and `/save-total`. A plain create or edit
can't write `approval`, `approved_by` or `approved_at`, and changing the
discount re-opens the gate. Each quote gets `valid_until` (date + 30 days);
an open quote past it shows as Expired in the list and workspace, and the
date can be extended from the workspace.

**Tax invoices.** The server assigns numbers as `PREFIX/26-27/0001`, one
series per financial year, unique per company. Totals, GST and round-off to
the rupee are computed from line items; IGST applies when the place of supply
is outside the office's `home_state` (default Telangana). Paid, balance and
Paid status come from recorded payments, never from the form, and deleting a
payment reverses it on the invoice. **Create invoice** on a sale
(`POST /invoices/from-sale/{id}`) builds the invoice from the sale and its
quotation (lines, discount, GST, customer, project) and links it by
`sale_id`. Such an invoice mirrors the sale's payments and isn't counted
again in receivables. Payments are recorded with the ₹ button on the invoice
list; the print shows the amount in words.

**Payroll.** `GET/PUT /api/v1/payroll/policy` holds per-company switches for
PF (12% of basic, ₹15,000 ceiling), ESI (0.75% / 3.25% up to ₹21,000 gross)
and Telangana Professional Tax (₹150 / ₹200 slabs), all off by default,
plus the basic and HRA split. Each run stores basic, HRA, special allowance
and employee and employer contributions; net pay is after statutory
deductions. Recalculating a month replaces its Draft and hands back its
commission payouts; an Approved or Paid run blocks recalculation. Status goes
Draft → Approved → Paid (Approved can reopen to Draft; Paid is final). Each
run has a printable payslip.

Logic: `lifecycle.py` (`invoice_totals`, `invoice_payment_state`,
`payroll_statutory`), `server.py` (`normalize_invoice`, `_sync_invoices`),
`api_hr.py`. Tests: `test_quote_hardening.py`, `test_invoicing.py`,
`test_payroll_statutory.py`.

## Roll-out

1. In Role Manager, set **Reports to** for each person who raises requests.
2. Give the finance team's role `approve` on Cashbook.
3. Check the policy (limit, receipt rule, categories) under Money Requests →
   Policy.
4. Make sure at least one active wallet exists to pay from.
5. The Finance menu is on by default now. Set `REACT_APP_SHOW_FINANCE=false`
   to hide it.
6. Staff with role-based access need the new **Money Requests** and
   **Profit & Loss** pages granted in Role Manager. Admins see them already.


## P&L is stated before GST

Deal P&L, Company P&L and Project P&L all count money before GST
(`lifecycle.net_of_gst`, `po_net`, `mo_net`): GST charged to a customer is
owed to the government, and GST paid to a vendor is claimed back as input
credit, so neither is income or cost.

- Revenue = sale value − `tax_total`. A sale converted from a quotation
  records the GST inside its value (`tax_total`, also on its project); sales
  converted before this were filled in once at startup (`sale-gst-1`).
  Imported sales don't say how much GST they include and count as booked.
- Vendor cost = PO `subtotal` and vendor-order `actual_amount` (pre-tax).
- Balances, collections and receivables are unchanged: they are what the
  customer actually pays, GST included.

The Profit & Loss screen states this in a persistent banner next to the tabs (`GstNote` in
`frontend/src/pages/ProfitLoss.jsx`), not just the page subtitle: a non-accountant comparing these
numbers to a GST-inclusive invoice total could otherwise read a correctly lower figure as money
missing.

## Cash books from the Receipts & Payments book

The monthly sheets (Apr-26 … Sep-26: Date, Description, Q.NO, V.NO, a
Receipt / Payment pair per wallet, Remark) load as Cashbook wallets and
entries (`go_live_import._cash_books`). A wallet's opening balance is its
first month's Opening Balance; when a later month opens on a different
figure, a "Balance adjustment" entry follows the sheet, and every month's
closing is checked against the sheet's Closing Balance (mismatches appear in
the load report). Classification:

| Rows | Category | In P&L |
|---|---|---|
| petty advances, cash handovers, Fixed Deposit, salary advances | Transfer | no |
| a quote number or "… cust" | Customer receipt (linked to the quotation) | receipts never are |
| payments to a vendor in the CRM | Vendor payment | as vendor cost, unless that vendor has valued POs in the same financial year (then the PO carries the cost) |
| everything else (transport, Map painting, salaries, rent, EB…) | the expense head, spellings merged | yes |

Entries carry `pnl_exclude` for the rows kept out of P&L. A full load brings
the cash books; data loaded before this got them once at startup
(`cash-books-1`), or Admin can run `POST /api/admin/go-live/sharepoint/cash-books`.
`pnl_exclude` is always set server-side (a wallet transfer, or a vendor payment already costed
through its purchase order) — never a form field a person fills in. The Cashbook entry list shows
a "Not in P&L" badge next to the category on any such row, so it's visible why an entry doesn't
show up in the P&L total, rather than needing to be reconciled by hand.

## Receivables ageing (`GET /finance/receivables`)
Source: issued invoices (Sent or Paid) with a balance, from the CRM and from Tally. Draft and Cancelled are not receivables.
`basis=due` ages from the due date (an invoice with none is aged from its date and flagged); `basis=invoice` from the invoice
date. Buckets: not yet due, 1–30, 31–60, 61–90, over 90 days. Sums are made in whole paise and returned as exact text, so the
buckets add up to the total. Shown on the Outstanding page; reconciles with its "Invoice Outstanding" figure.

## Money rules that keep the books honest
- A Draft invoice stays a Draft however much is received against it or its order. Issuing it (Sent) is a deliberate step,
  and only then does it read Paid once the balance is nil (`lc.invoice_payment_state`).
- Money in can't be recorded against a cancelled order or a Cancelled invoice (409). A refund still can.
- What is owed has one rule (`accounts_desk.owed_on_order` / `owed_on_invoice`), shared by Outstanding, Receivables and the
  Accounts desk: a cancelled order owes nothing; a Draft, a Cancelled or a sale-linked invoice is not counted on its own.
- A cancelled order is no revenue in the Deal P&L or the Company P&L (`finance_lineage.sale_cancelled`).
- Receipt numbers PY-YYMM-NNN are claimed once (`_claim_series_no`), so two receipts saved together never share a number.
- A receipt takes its division from its order (or its invoice's order), whatever the form sends.

## Recording a payment twice
`POST /payments` accepts `request_id` (one per "Record payment" attempt, kept across retries). The same id again returns the
saved payment instead of recording a second one. Without an id the old behaviour stands. The id is per company.

## E-way bills and company GST details

See `docs/EWAY_BILL.md`: Master Data → Company & GST (GSTIN, dispatch places, bank and UPI on the invoice) and the
e-way bill on each issued tax invoice.

## Bank / cash payment split

See `docs/PAYMENT_SPLIT.md`: on a sales order, how its full value with GST is to be paid by bank and in cash, with the
received and due on each part, UTR on bank receipts (shown on the order's payment rows) and the cash-limit warning (section 186 of the Income-tax Act, 2025, old section 269ST).
