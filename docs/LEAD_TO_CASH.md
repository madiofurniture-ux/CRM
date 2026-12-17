# Lead to Cash: integrity rules

The chain Visitor → Lead → Quotation → Sales Order → Invoice → Payment follows the Salesforce model: a Lead converts once,
an Opportunity (our lead) has one primary Quote that syncs to the pipeline, and an Order is the record of what was sold.
These rules came out of the December 2026 Lead-to-Cash audit (top-5 fixes 1–4).

## One record per conversion

Each conversion makes at most one record, even when two people press the button at the same moment or a sync runs twice.
The database enforces it with partial unique indexes (`server.INTEGRITY_INDEXES`, built at start-up by
`ensure_integrity_indexes`):

| Collection | Field | Meaning |
|---|---|---|
| leads | visitor_id | one lead per walk-in |
| sales | quote_id | one order per quotation |
| invoices | tally_guid | one CRM copy per Tally invoice |
| payments | tally_row_key | one CRM copy per Tally receipt line |
| quotes | primary_lead_id | one primary quotation per lead |

Every index is per company (`tenant_id` first) and only covers rows where the field is filled. The code that inserts
catches `DuplicateKeyError` and returns the record that won (`_visitor_to_lead`, `_create_sales_order_and_project`, the
Tally ingest).

If a company already holds duplicates, its index can't be built. Admin → `GET /admin/integrity` lists each rule, whether
it is enforced, and the duplicate groups with their ids. After clearing them, `POST /admin/integrity/check` builds the
indexes again.

## Approving is not winning

A quotation becomes an order only when someone presses **Convert to Sale** (`POST /convert/quote-to-sale/{id}`).
Approving a discount (`POST /quotes/{id}/approve`) signs it off and nothing else: no sales order, no project, no
wallet or incentives. Until 13 Dec 2026 approval also converted, so an admin approving their own discount while still
building a quotation turned it into a Confirmed order (AF-2612-237 became MF 220).

Stages: saving totals (`POST /quotes/{id}/save-total`) and an approval move an open quotation to **Negotiation**
(`_quote_to_negotiation`): forward from New / Qualified / Quoted, and back from an approval-review stage once nothing
waits for sign-off. A discount still waiting for sign-off leaves the stage as it is. Won, Lost, a stage the workflow
doesn't list, a workflow without Negotiation, and a quotation that already has an order are never moved.

Why: Salesforce leaves the opportunity open when a quote is approved (Closed Won is set by hand, and an order is made
from the quote on purpose); Dynamics 365 keeps an approved quote Active until someone presses Win Quote, and
Create Order is a separate step. Both treat "won" as a deliberate act, never a side effect of approval or saving.

## Reopening a quotation

An order made by mistake (the wrong quotation converted, or the customer had not confirmed) can be undone with
**Reopen quotation** on the quotation's page. Administrators and anyone with the "Convert quotations to sales" access
can use it, because whoever may make an order may take it back.

What happens:
- The order, the project made with it, the project's wallet, its earned (not yet approved) incentives and the tasks
  linked to the order or project go to the recycle bin. Stock held for the order is let go.
- The quotation goes back to **Negotiation** with its own lines and prices, editable again. Changes made later on the
  order (Amend order) are not carried back. The lead goes back to Negotiation if it has no other order.
- Convert to Sale then makes a fresh order when the customer confirms.

It is refused, with the reason, once anything real hangs off the order: money received, a payment, an invoice, a
purchase order or vendor order, a delivery challan, installed items, a project that existed before the order, other
quotations on the project, spends or wallet entries for the project or the order (from any wallet), or an incentive already approved or paid. Those
orders are changed with Amend order, or cancelled if the deal is off.

How the big CRMs do it: Dynamics 365 Sales has **Reopen Opportunity** on a won opportunity and lets you revise its
quote once the order is cancelled; Salesforce lets you move a Closed Won opportunity back to an open stage, while orders
already activated stay as they are. MADIO follows the same idea and adds the guard: only an order with nothing
recorded against it can be undone.

## Orders made by Approve

Until 13 Dec 2026 (PR #133) approving a quotation's discount also made a Confirmed sales order and project, so a
quotation an admin was still building could become an order. **Admin → Data check → Orders made by mistake**
(`GET /admin/mistaken-orders`) lists them: an order made from a quotation with no "convert" activity (Convert to Sale
writes one) whose quotation was approved within five minutes of the order ("Made by Approve"), plus older orders made
from a quotation before the fix with no Convert on record either ("No Convert on record", less sure). Go-live imports
are left out. Each row shows what hangs off the order. Ticked rows go through Reopen quotation
(`POST /admin/mistaken-orders/reopen`), so the same guard applies: an order with money, an invoice, a PO, a challan
or a paid incentive is refused and stays. Admins and the "Convert quotations to sales" access only.

Reopen also takes the architect's referral payout made for the order (by `sale_id`) while it is only Earned, and
leaves the referral share on the quotation for the next order.

Salesforce and Dynamics 365 handle the same clean-up as a report plus a mass update: a list of Closed Won
opportunities with no close action, then Reopen Opportunity / back to an open stage for the ones picked. Activated
orders are cancelled, not reopened, in both.

## Locked once it is an order

A quotation that became a sales order is the record of what was sold:

- its money fields (`QUOTE_LOCKED_MONEY`: discount, discount %, GST rate, transport, deal price) and builder sections are
  refused with 409 (`_refuse_won_quote_money`);
- its lines can't be added, edited or deleted (`_refuse_locked_quote_line`);
- it can't be revised (`quote_revise`);
- the routes that reprice it directly refuse too (`_refuse_won_quote`): Save total, the D&W markup, a vendor estimate
  and vendor costs from Procurement or a price list.

Lines of an older version are locked too: a revision makes a new version and keeps the old one as it was. Changes after
the sale are made on the order with **Amend order** (`docs/SALE_AMENDMENTS.md`): lines, quantities, prices and the
order's discount and transport, each amendment kept with who, when and why. The workspace hides Revise and shows a note,
with a link to amend the order, once an order exists.

## Price changes are logged

Editing a quotation line's rate, qty, discount, MRP, description or product writes an activity entry
(`record_activity("quote", …, "line_update")`) and a "Price changed" note on the quotation's Activity timeline
(`_quote_line_price_log`, log kind `price-change`). Deleting a line is logged too, and so is each line the D&W markup or
vendor costs reprice (the new selling rate only, never the landing price).

## One primary quotation per lead

Since the go-live fixes the primary is chosen per lead **and division** (`primary_division`; a lead won in one
division keeps its other divisions in the pipeline) — `docs/DATA_MODEL_FIXES.md`.

A lead can carry several quotations (options, other divisions). Only one is primary, as in Salesforce's synced quote:

- the first quotation on a lead becomes primary; when the primary closes or moves to another lead, the newest open one
  takes over (`_ensure_primary_quote`, `_quote_primary_follows_lead`); if it is deleted, pipelines count the newest open
  one until another quotation is saved or chosen;
- Quote page → **Make primary** (`POST /quotes/{id}/make-primary`, quotation edit grant) chooses another;
- pipeline totals count one quotation per lead (`lifecycle.one_per_lead`): the primary, else the newest open one. A lead
  that is already won adds nothing. The Sales Tracker picks it from all open quotations before the period filter, so a
  lead whose primary is dated outside the period adds nothing that period. The Sales dashboard (`open`, `open_value`, `by_stage`; the rest are
  `open_alternatives`) and the Sales Tracker's open value follow it. Sibling quotations stay open; they are just not
  added to the pipeline twice.

## Tally receipts reach the invoice

The Tally pull (`_ingest_receipts`) treats a receipt by the bill it names:

- **a Tally invoice:** linked to it, as before;
- **a CRM invoice, and a CRM receipt already holds the same money** (same invoice or its order, amount within ₹1, dated
  within `TALLY_RECEIPT_MATCH_DAYS` = 7): that CRM receipt is stamped `tally_confirmed_row_key` / `tally_confirmed_at`, and no
  second payment is kept;
- **a CRM invoice, money taken only in Tally:** saved as a payment against the invoice and its order (`tally_sale_applied`),
  so the order's `paid` and the invoice balance come down. A later edit in Tally moves the order by the difference only.

A receipt cancelled in Tally takes its effect off again and clears the confirmation. The payment's division is the
invoice's (else its order's), no longer always "Furniture".

## Credit notes go to Tally

Finance → Tally → **Queue credit notes** (`POST /finance/tally/outbox/queue` `{kind: "credit_note"}`) sends each credit note
as a Credit Note voucher (`tally.build_credit_note_xml`; voucher type mapping `credit_note_voucher_type`, default "Credit
Note"): sales and output GST debited, the customer credited Agst Ref the invoice, REMOTEID `madio-crm:credit_note:<id>`.
The outbox sends ledgers, then invoices, then credit notes, then receipts. Queuing a credit note also queues its invoice when
that hasn't reached Tally, and the connector holds the credit note (`depends_on`) until the invoice is sent or is ahead of it
in the same batch. A cancelled credit note already in Tally is reported "manual".

The connector's collect (`GET /tally/outbox`) claims each item in one write that re-checks it is still free, so two
connectors asking at once never post the same voucher twice.
