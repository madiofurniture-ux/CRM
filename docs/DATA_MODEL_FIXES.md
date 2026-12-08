# Go-live data model fixes

The first four critical fixes from the December 2026 go-live data model audit (score 62/100). The audit itself is
published as a page; this file records what the code now does.

## One ledger for customer money

Customer receipts live in one collection, `payments` (Salesforce: one Payment object). Payments & Tax Invoices
(`/payments`, `POST /finance/payments`) still saves its split receipt in `finance_payments` (bank transfer with GST, and
the Other / Direct Settlement part, with the privacy mask on that screen), and now also writes it into `payments`
(`server._split_to_ledger`):

- one ledger row per leg: the bank transfer (mode `Bank`, GST included, UTR in the remarks) and the Other part (mode
  `Other`), each with `finance_payment_id`; the split keeps their ids in `ledger_payment_ids`;
- the order is the split's `deal_id` when it names one, else its project's order (`_split_target`); project and
  customer follow; the links are checked before anything is saved;
- each row goes through `_record_receipt`, the same path as Record payment, so the order's paid / balance, invoice
  balances, payment reminders, project payment status and P&L count it;
- the Other part that the split already put in a wallet is linked to that Cashbook entry (`cashbook_entry_id` ↔
  `customer_payment_id`), never banked a second time.

Splits saved before this: Admin → Data check → **Receipts from Payments & Tax Invoices** (`GET|POST
/admin/finance-payments/ledger`, `/ledger/undo`). A receipt that matches a Record-payment row on the same order (or
project), for one of its amounts, within a week starts unticked (`may_be_recorded`), so the same money isn't counted
twice. Adding is idempotent; undo takes the rows out and the order's paid follows.

## A vendor order is costed once

A vendor order (`manufacturer_orders`) linked to a purchase order (`po_id` ↔ `manufacturer_order_id`) is one purchase
seen from two screens. When that PO is committed it carries the cost and the vendor order is left out
(`finance_lineage.counted_mos`): Deal P&L, Company P&L (`company_pnl`) and the Project P&L report (`csv_engine`). A
vendor order whose PO is still a draft, or that has no PO, is counted itself.

## Numbers are handed out once

Every document number is given by an atomic per-company counter, like quotation numbers (Salesforce Auto Number):
`server._claim_series_no(collection, field, candidate, user)`. The old "highest + 1" read still proposes the candidate
(`INV/26-27/0042`, `MF 118`, `PRJ-2612-007` …); its text before the trailing digits is the series, the counter
(`record_counters`, key `<collection>.<field>:<series>`) is raised to it with `$max` and moved on with `$inc`. Two saves
at once get two numbers; typed or imported numbers are never handed out again. Used for tax invoices (given last in
`normalize_invoice`, after every check, so a refused save leaves no gap), credit notes, sales orders, projects,
purchase orders, vendor orders, delivery challans and service tickets.

Partial unique indexes back it (`server.INTEGRITY_INDEXES`, Admin → `/api/admin/integrity`): `invoice_no` (with
`tally_guid`, so Tally vouchers keep their own numbers), `credit_note_no`, `sale_no`, `project_no`, `po_no`,
`order_code`, `dc_no`, `ticket_no`. If a company already has duplicates, that index isn't built and the integrity page
lists them; after fixing them, "Check again" builds it.

## Owners are accounts

Salesforce keeps OwnerId and shows the name. Records here name their owner (`by_user`, `assigned_to`, `attend_person`,
`created_by`), and "own" / "team" scope compares names. Now (`backend/record_owners.py`):

- each owner name has a server-owned id beside it (`by_user_id`, `assigned_to_id`, `attend_person_id`,
  `created_by_id`; `record_owners.OWNER_FIELDS`), filled on every save through the shared record routes
  (`_stamp_owner_id` in `make_crud`): the signed-in person's id when the name is theirs, else the one account with that
  name; a picker's id is kept when that account has that name;
- two accounts in one company can't have the same name (`_refuse_same_name` on add and rename, 409);
- renaming a person moves their records to the new name (`record_owners.rename` from `PUT /auth/users/{id}`): by id,
  and by the exact old name on records saved before ids when nobody else had that name; project `sales_rep_id` and
  user incentive payees follow too;
- existing records get their ids in the background at each start-up (`fill_owner_ids`, only names one account holds,
  only empty ids).

Scope still matches the name, which now stays in step with the account.
