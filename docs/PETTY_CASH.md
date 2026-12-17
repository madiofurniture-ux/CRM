# Petty cash: wallets, statement and Tally

Petty cash lives in **Wallets & Cashbooks** (`/cashbook`): each person's float, site cash box or project wallet is a
wallet. Money requests (`docs/FINANCE.md`) are paid out of a wallet. The old flat Petty Cash ledger is read-only history.

## Recording spend

- **Log Expense** asks for the amount, **Spent on** (the day it was spent; blank = today, never a future day), **For
  project** (any project, else the wallet's own project, else overhead), the category, mode, staff, note and receipt.
  - A project link fills its order, quotation, lead and division (`resolve_money_links`, the same as money requests).
  - A spend with no project link in a project wallet counts against the wallet's project.
- **Categories** are the company's own list (Money Requests → Policy). The older fixed list shows only when no policy is
  loaded. The Tally mapping uses the same list.
- **Receipts.** At or above the policy's receipt limit (default ₹500), a spend needs a receipt photo: without one it is
  refused ("Attach a receipt photo for spends of ₹500 or more."), the same rule money requests already follow. The
  screen checks it before sending and marks the receipt field as needed.
- **Approval.** An expense starts Pending and debits the wallet only when approved
  (`POST /cashbook-entries/{id}/approve`).
  - The decision is claimed in one write (Pending → Approved / Rejected), so two people approving at once can't debit the
    wallet twice: the second gets 409.
  - With *strict overdraft* the debit only happens while the balance still covers it, checked in the same write.
    Otherwise the entry goes back to Pending.
- **Top-ups** carry a date too. **Top up to limit** on a wallet card, and **Top up** on the statement, open a top-up for
  exactly what is missing to the wallet's imprest limit.
- **Money-request payouts** carry the transfer date as the entry's `date`.

## Logging a spend (phone first)

**Log a spend** (button on the wallet screen, a round **Spend** button on a phone, and **Log spend** on a record's
Expenses list) opens one sheet (`components/finance/QuickExpenseSheet.jsx`): amount, the wallet it was paid from
(remembered on that phone; wallets that follow Tally are left out), category chips, **Spent for**, the day, cash / UPI /
bank, a note and a receipt photo taken with the camera.

- **Spent for** is a lookup (Salesforce lookup field, `components/finance/RecordLookup.jsx`): Overhead, or a
  **Project**, **Quotation** or **Sales order** found by its number or the customer's name
  (`GET /finance/link-lookup?type=project|quote|sale&q=`: labels only, 20 newest, this company, the Role's divisions).
  The server fills the rest of the chain (`resolve_money_links`): a spend on the quotation also lands on its sale,
  project and lead, and takes their division.
- A spend still **Pending** can be corrected (pencil on the row, `PUT /cashbook-entries/{id}`) by the person who logged
  it or an approver. Once approved or rejected it is locked.
- **Approval** buttons follow the Role (Cashbook *approve*), not only admins. Nobody but an admin approves their own
  spend (403), the same rule as money requests. Delete needs Cashbook *delete* and is offered once a spend is decided.
- Logging, correcting, approving, rejecting and deleting go into the activity trail; a spend tagged to a project /
  quotation / sale also shows on that record's timeline ("Expense logged: ₹… Category").

## The wallet as a cash book

Under the wallet cards the selected wallet reads like a cash book for **This month / Last month / All time**
(`GET /cashbooks/{id}/book?start=&end=`, `petty_cash.day_book`): **Opening**, **Money in**, **Spent**, **Waiting**,
**Closing**, then every entry with what it was **For** (a link to the record) and the **Balance** after it. Pending and
rejected spends are listed but don't move the balance (shown as "—"). Balances are worked back from the wallet's own
running balance, as the statement does. Receipt photos stay off the list and open on their own
(`GET /cashbook-entries/{id}/receipt`). "Waiting for approval" across wallets is one read (`GET /cashbooks-pending`).

## Expenses on a record

Project, Quotation and Lead pages carry an **Expenses** related list (`components/finance/ExpensesCard.jsx`), and the
Sales Register opens the same list per order (receipt icon on the row). It shows the deal's spends: wallet spends tagged to
any record of the quote → sale → project chain (a lead's list covers everything that came from it) and money requests
still open, with **Spent** and **Waiting approval** totals and a link to the **Deal P&L**
(`GET /records/{entity}/{id}/expenses`, `petty_cash.deal_ids` / `record_spends`; Cashbook *view*; amounts hidden in
privacy mode). Vendor payments against a PO / vendor order, transfers and refunds are left out: they are costed elsewhere.
These spends are the same ones Deal P&L and Company P&L already count (approved only, before GST rules unchanged).

The project petty cash widget on Projects now counts spends tagged to the project from **any** wallet, plus untagged
spends in the project's own wallet (it used to see only the project's own wallets).

## Fixed in this review (2026-12)

- Deleting a **pending or rejected** spend used to add its amount back to the wallet, although it had never been taken
  out: the wallet balance grew by the deleted spend. Only an approved entry changes the balance on delete now.
- Approve / reject buttons showed only to admins; finance staff with Cashbook *approve* couldn't approve on screen.
- Self-approval of a wallet spend was possible.
- The wallet screen opened every wallet's full entry list just to total the pending spends.

## Petty cash statement

Use **Statement** on the wallet screen (`GET /api/cashbooks-statement?start=&end=&mask_other=`, `petty_cash.statement`).
For the period, it shows one row per wallet:

- opening, money in, money out and closing balance;
- what is waiting for approval;
- the top spend categories;
- entries not yet in Tally;
- the top-up needed to the imprest limit.

There is also a total row and spend by category across all wallets.

- **Dates.** Each entry counts on its own date: the spend date, else the day it was approved, else the day it was
  made, all in India time (`tally.petty_voucher_date`).
- **Balances** are worked back from the wallet's own running balance. A wallet's opening figure from before the CRM, or an
  older entry with no date, can't make the statement disagree with the wallet card.
- **Privacy mode** hides every amount on the server (`petty_cash.mask`). Counts stay visible.

## Petty cash → Tally

Wallets that are **not** linked to a Tally ledger are CRM-only, so Tally never heard of their spending. Those wallets can
now be sent to Tally through the same outbox and office connector that already send invoices and receipts
(`docs/TALLY_CONNECTOR.md`).

**Set up (Finance → Tally Sync → Send petty cash to Tally; needs Cashbook *approve*):**

1. **Expenses go to (default):** the expense ledger a spend posts to when its category has no ledger of its own.
2. **Top-ups come from:** the bank or main cash ledger that fills the floats, e.g. HDFC Bank.
3. **Wallets:** give each wallet that should go to Tally its Cash-in-Hand ledger name, e.g. "Petty Cash - Ravi". Leave it
   blank to keep a wallet CRM-only. A ledger Tally hasn't sent the CRM yet is created under *Group for new wallet
   ledgers* (default Cash-in-Hand) before its first voucher.
4. **Expense ledger by category** (optional).
5. **Queue petty cash** from a date. The connector posts on its next run (`push_to_tally = yes`). The outbox shows what
   Tally answered.

**What goes across**

| CRM | Tally |
|---|---|
| Approved spend | **Payment** voucher: the category's expense ledger Dr, the wallet's ledger Cr. Narration: wallet, category, note, who, project. The UTR is the reference. |
| Top-up | **Contra** voucher: the wallet's ledger Dr, the "top-ups come from" ledger Cr. |
| The wallet's ledger, first time | Ledger master under the cash group. |

**Not sent, with the reason shown:**

- pending or rejected entries;
- payments to a vendor or against a PO / vendor order: record them in Tally against the vendor's bill;
- customer receipts and refunds;
- transfers (`pnl_exclude`);
- entries that came from Tally;
- anything in a wallet that follows Tally (`cashbooks.tally_ledger`), because Tally writes those.

**Safety rules**

- Every voucher carries `REMOTEID = madio-crm:petty-expense:<entry id>` (or `petty-topup`).
  - Queueing again sends nothing when the entry is unchanged ("unchanged").
  - An entry that changed after it was sent goes as **Alter** of the same voucher.
- **Vouchers coming back from Tally** (`_ingest_money_vouchers`):
  - The CRM recognises its own petty cash vouchers by REMOTEID and doesn't add the wallet's side again, even after that
    wallet is later linked to its Tally ledger.
  - The bank side of a top-up lands on the bank wallet (when that ledger is linked) as a **Transfer**, kept out of P&L.
- **Order.** Vouchers are posted in date order, with top-ups and spends together, so the wallet ledger doesn't dip
  below zero in Tally.
- **Amounts** are whole paise. A voucher that doesn't balance is refused in the CRM.
- **Ledger mapping rules.**
  - A wallet ledger can't be one that a Tally-driven wallet already follows: it would come back into that wallet.
  - Wallets of another company can't be mapped.
  - Every mapping change and queue goes in the audit log.
- **Deleting an entry** (see "Deleted after it reached Tally" below).

### GST on a bill (decided 2026-12-08)

GST is taken out only when the bill shows the **seller's GSTIN**. On the spend sheet, tick "Bill shows the seller's
GSTIN", type the GSTIN, the GST on the bill and the bill number, and tick IGST when the seller is in another state.

- `amount` stays what was paid (GST included); the wallet moves by the whole amount.
- Stored on the entry: `vendor_gstin` (checked: 15 characters), `gst_amount` (less than the amount), `gst_igst`, `bill_no`
  (`server._petty_gst_fields`). GST without a GSTIN is refused.
- Tally: the expense ledger gets amount − GST, input CGST + SGST get half each (IGST the whole when `gst_igst`), the
  wallet is credited the whole amount, and the voucher carries `PARTYGSTIN`. Input ledgers: the petty mapping's own
  (`input_cgst_ledger` …), else the main mapping's purchase ones. Missing ledgers: the entry reports why and is not sent.
- P&L: `finance_lineage.spend_cost` counts amount − GST (input credit is not a cost), in Deal and Company P&L. The project
  petty summary and the wallet still show cash paid.
- Without a GSTIN nothing changes: the whole bill is expense.

### Project cost centres (decided 2026-12-08)

A spend tied to a project (its own `project_id`, or the project of the quotation / order it was tagged to, or a project
wallet) is booked in Tally to that project's **cost centre**: `PRJ-0012 Anita Rao` (`tally.cost_centre_name`: number +
customer, 60 characters). The first time, the cost centre master is queued ahead of the voucher (outbox kind
`cost_centre`, category = `cost_category`, default "Primary Cost Category"); Tally answering "already exists" counts as done.

- On by default (`petty_mapping.project_cost_centres`); untick it on the Tally page to stop.
- In Tally the expense ledgers need **Cost centres are applicable = Yes**, or Tally ignores the allocation.
- Overhead spends (no project) carry no cost centre.

### Deleted after it reached Tally (decided 2026-12-08)

Deleting a wallet entry in the CRM never changes Tally by itself.

- A voucher **still waiting** in the outbox (pending / failed) is called off (`cancelled`), so it never reaches Tally.
- A voucher **already in Tally** is flagged on its outbox row (`deleted_in_crm`: when, who, amount, date, category, note)
  and listed under Finance → Tally → Send petty cash → "Deleted in the CRM, still in Tally"
  (`GET /finance/tally/petty/deleted`, Cashbook view). The accountant removes or cancels the voucher in Tally, then
  presses **Removed in Tally** (`POST /finance/tally/petty/deleted/{id}/done`, Cashbook approve), which records who and when
  (`deleted_handled`). The outbox row itself stays "sent". Both are audited.

**Still to check:** the XML follows Tally's import format but **hasn't been run against your live Tally yet**. Queue a
few entries first (one with GST, one on a project) and check them in Tally.

## Where

- **Backend:**
  - `backend/tally.py`: `validate_petty_mapping`, `petty_kind`, `petty_voucher_date`, `build_petty_expense_xml`,
    `build_petty_topup_xml`, `petty_gst`, `clean_gstin`, `cost_centre_name`, `build_cost_centre_xml`.
  - `backend/petty_cash.py`: the statement, the cash book (`day_book`) and spends on a record (`deal_ids`, `record_spends`).
  - `server.py` "Petty cash → Tally" block: `GET|PUT /finance/tally/petty-mapping`, `POST /finance/tally/petty/queue`,
    stored as `tally_connections.petty_mapping`.
  - Cashbook routes: `_petty_day`, the approve claim, and `/cashbooks-statement`.
- **Screens:**
  - `components/finance/TallyPettyPanel.jsx` (on Tally Sync).
  - `components/finance/PettyCashStatement.jsx`.
  - `pages/Cashbook.jsx`, `components/finance/QuickExpenseSheet.jsx`, `RecordLookup.jsx`, `ExpensesCard.jsx`.
- **Tests:**
  - `backend/tests/test_petty_cash_tally.py`, `backend/tests/test_petty_tally_gst_costcentre.py`.
  - `frontend/src/components/finance/pettyCash.test.jsx`.
  - `backend/tests/test_petty_cash_links.py`, `frontend/src/components/finance/pettyCashLinks.test.jsx`.

## Where it sits (Dec 17 2026)

Petty Cash now sits right after Wallets & Cashbooks in every menu (side menu, bottom strip, shortcut codes) and is
the first tab on the Cash strip, because petty cash is a small cashbook. Salesforce keeps related lists next to their
parent record; Dynamics groups petty cash with cash and bank journals. Same idea: one place for cash.
