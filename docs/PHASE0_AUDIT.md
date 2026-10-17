# Phase 0 audit — UI, forms, finance (baseline `8274c82` + `4e6f003`)

## Baseline (verified 2026-10-14)
* `origin/main` = `8274c82` (contains the modern UI `471658d`, Architect Studio, configurable forms through `8cd9dcb`, and three later fixes by others: confidence-star parsing,
  block-past-follow-up on new leads, table action-icon alignment). `origin/codex/modernize-crm-ui` = `f5aa69d` (already in `main`; not `471658d`).
* Work branch `codex/crm-ux-slices` = `origin/main` + merge of local `codex/verification-fixes` (`4e6f003`, the audit fixes; clean merge). Nothing pushed.
* Production (as of last check): Render API and Netlify both on `8cd9dcb`; `main` has since moved (3 commits) and its deploys were not re-checked. Staging isolation unverified.
* Preview risk unchanged: Cloudflare Pages branch previews proxy `/api/*` to the production API; no write test may use one. All browser tests here use a local in-memory server.

## Forms (retain)
`backend/forms.py` + `form_configs` (draft/published/superseded versions, audit, restore), enforcement for Leads, Customers, Projects; `FormDialog`, `DynamicForm`, `FormBuilder`.
Gaps against the brief: no per-stage forms; division-specific forms exist only as a per-division config for the same module; no division/MAP/Furniture/D&W *product* forms; no
field-type registry beyond text/textarea/number/date/select/boolean/phone/email; the form version used by a submission is not stored on the record; Quotations not wired.

## Finance — what exists
Collections: `payments` (flat ledger against a sale/invoice), `finance_payments` (split bank/Other + GST), `invoices`, `sales`, `petty_cash` (read-only history), `cashbooks` +
`cashbook_entries` (wallets), `money_requests` (approval → paid from a wallet), `purchase_orders`, `manufacturer_orders` (+ payments), payroll (`api_hr.py`), budgets (`api_budget.py`),
`finance_lineage.py` (visitor→profit, deal/company P&L, before GST), Tally import (read-only).

## Highest-risk integrity findings (evidence in code)
1. **Money is `float`** end to end (`lifecycle.money()` returns float; `$inc` on floats). No Decimal / minor units. Totals can drift by paise.
2. **Posted money can be hard-deleted.** `DELETE /payments/{id}` and `DELETE /cashbook-entries/{id}` remove the row and re-derive balances; no reversal record, no reason, and only the
   generic activity trail. The brief requires reversals/credit notes instead.
3. **No idempotency on payments.** `POST /payments` accepts a repeat (double-click/retry) as a new payment; `payment_id` comes from "max + 1" over a 5000-row read, which can collide under concurrency.
4. **No customer-receipt allocation model.** A payment points at one sale and/or one invoice (`against_*`); no split across invoices, no unallocated advance, no receipt balance.
5. **No supplier-bill entity.** Purchase/manufacturer orders carry payments, but there is no bill (invoice number/date/due) to detect duplicates, age or approve. "Payable" cannot be derived reliably.
6. **No bank/cash account register or reconciliation**; cashbooks are wallets for expenses, not bank accounts. No transfer type that is excluded from P&L other than the `pnl_exclude` flag set at import.
7. **Two payment ledgers** (`payments` and `finance_payments`) and Tally-sourced invoices (`source="tally"`) — overlapping sources of truth for "collected".
8. `PUT /projects/{id}` lets anyone with project edit change `value`, `paid`, `estimated_value` (only cost/margin/incentive/petty-cash budget are gated).
9. Timeline writes for quotes and projects (`POST /log/{entity}/{id}`) have no permission check (leads fixed in `4e6f003`).

## Decision needed before Phases 3–5 (stopped here on purpose)
The brief says: if the audit shows a material accounting-model gap, document the decision instead of an unreliable workaround. Items 1–5 are that gap. Proposed, **not implemented**:
* Money: integer paise (`*_minor`) added beside the float fields, written by new code and backfilled read-only; float fields remain the legacy view for old screens. Needs a migration + rollback plan (additive, no overwrites).
* Reversal, not deletion: a `reversals` model (original id, amount, reason, by, at), the original row marked `reversed` and excluded from balances; `DELETE` kept for drafts only. Needs owner sign-off because it changes an existing endpoint's behaviour.
* Idempotency: client `Idempotency-Key` stored with a unique index per tenant on `payments`.
* New collections: `receipt_allocations`, `supplier_bills`, `bank_accounts`, `bank_statement_lines`, `reconciliations`, `finance_settings`, `approval_limits` (all `TENANT_COLLECTIONS`).
* No general ledger. Reports stay derived from posted source records with the definitions listed in `docs/FINANCE.md`.
Owner decisions: (a) approve additive minor-unit fields and reversal model; (b) which of `payments` / `finance_payments` is the receipts source of truth going forward; (c) numbering and payment-term policy; (d) approval limits and who may self-approve.

## Plan
| Phase | Scope | Depends on | Acceptance |
|---|---|---|---|
| 1 (this branch) | Sales-journey menu, Quick add lead, route map + tests; earlier: audit fixes | — | `docs/NAVIGATION.md` checks; 88 frontend tests |
| 1b | Contextual links (lead→customer, quote→project/customer, invoice→payments); Follow-ups complete/reschedule UI; table → card views on phones | 1 | browser checks at 3 widths |
| 2 | Forms: stage/mode contexts, record the form version on save, product forms from verified catalogue attributes, Quotations (descriptive only) | 1 | forms tests + stored-version test |
| 3 | Finance core (after the owner decisions above) | decisions | allocation/idempotency/reversal tests |
| 4–5 | Controls, bank, costing, budgets, forecast, GST reports | 3 | report totals reconcile to source lists |

## Not done in this pass
Phases 1b–5. No finance code was changed. The Finance menu shows only today's real pages.
