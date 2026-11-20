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
- **Deleting an entry already in Tally** still deletes it in the CRM. The answer warns "delete its voucher in Tally too",
  and the deletion is audited (`tally.petty_deleted_after_send`).

**Not done (decide before relying on it):**

- No Tally cost centres per project: the project is in the narration only.
- A deleted or rejected entry is not removed from Tally automatically.
- GST on petty bills is not split out: the whole amount goes to the expense ledger.
- The XML follows Tally's import format but **hasn't been run against your live Tally yet**. Queue a few entries first
  and check them in Tally.

## Where

- **Backend:**
  - `backend/tally.py`: `validate_petty_mapping`, `petty_kind`, `petty_voucher_date`, `build_petty_expense_xml`,
    `build_petty_topup_xml`.
  - `backend/petty_cash.py`: the statement.
  - `server.py` "Petty cash → Tally" block: `GET|PUT /finance/tally/petty-mapping`, `POST /finance/tally/petty/queue`,
    stored as `tally_connections.petty_mapping`.
  - Cashbook routes: `_petty_day`, the approve claim, and `/cashbooks-statement`.
- **Screens:**
  - `components/finance/TallyPettyPanel.jsx` (on Tally Sync).
  - `components/finance/PettyCashStatement.jsx`.
  - `pages/Cashbook.jsx`.
- **Tests:**
  - `backend/tests/test_petty_cash_tally.py`.
  - `frontend/src/components/finance/pettyCash.test.jsx`.
