# Year end: this year's P&L beside last year's

**Where:** Profit & Loss → **Year end** (`frontend/src/components/finance/AnnualReport.jsx`).
**API:** `GET /api/finance/annual-report?fy=2026&division=&mask_other=true`.
**Logic:** `backend/annual_report.py` (pure), built on `finance_lineage.company_pnl`.
**Tests:** `backend/tests/test_annual_report.py`, `frontend/src/components/finance/AnnualReport.test.jsx`.

## What it shows

Pick a financial year (April to March) and, if you like, one division.

| Part | What |
|---|---|
| Statement | Each P&L line (sales, vendor orders & POs, project expenses, gross profit, overheads, salaries, incentives, net profit) for the chosen year and the year before, the change in rupees and in per cent |
| Collected from customers | Money received in each year, net of refunds, GST included (what customers actually paid) |
| By division | Revenue and gross margin for each division, both years |
| Overheads by category | Spend not tied to a deal, by category, both years |

**Print / Save PDF** puts the statement on the letterhead (official company logo, name, address and GSTIN from
Master Data). **Download CSV** gives the accountant everything above plus the month-by-month figures.

## Which periods are compared

- A **finished year** is compared with the whole year before (FY 2025-26 against FY 2024-25).
- The **year in progress** runs to today and is compared with **the same dates a year earlier**
  (1 April to 12 December 2026 against 1 April to 12 December 2025), so a part year is never set against a full one.
  The screen says so.
- A year that hasn't started is refused (400).

## The rules

The figures are the Company P&L's (`docs/FINANCE.md` → Lineage, and "P&L is stated before GST"), run once for each
period, so the two screens always agree. Before GST throughout, except money collected.

- Collected: payments In, less payments Out and Refund, by the payment's own date. Tally receipts are included; the
  Tally connector already keeps one receipt per payment (`docs/TALLY_CONNECTOR.md`). With a division picked, a receipt
  with no division isn't counted.
- Salaries are company-level, so a single-division view leaves them out (as on Company P&L).
- A change in per cent is left blank when last year's figure is zero.

## Who sees it

Cashbook **view on all records** (a whole-company report, like Creditors). Without it the server refuses (403) and the
tab says why. Privacy mode hides expenses and every figure built on them (project expenses, gross profit, overheads,
net profit, overheads by category) until the PIN unlocks them, as on Company P&L.

## Compared with Dynamics 365, Salesforce and Tally

- **Dynamics 365 Business Central**: financial reports (the income statement and others) are built from column
  definitions. A column can show the same period a year earlier, and the report can be exported to Excel. This is the
  model followed here: a prior-year column beside the chosen year, with the change.
- **Salesforce**: has no general ledger or P&L of its own. Profit reports come from partner accounting apps on
  AppExchange. Nothing to copy.
- **Tally**: the Profit & Loss A/c can show comparative columns for another period, and prints on the company's name.

## Not included yet

- **Balance sheet and trial balance.** The CRM doesn't hold capital, loans, fixed assets or bank balances as ledgers, so
  it can't produce them. Tally's books are still the place for these.
- **Annual GST return (GSTR-9) figures.** GST charged and claimed are on invoices and purchase bills, but the return
  needs Tally's or the GST portal's figures.
- **Closing the year** (locking entries, carrying balances forward). Entries stay editable.
