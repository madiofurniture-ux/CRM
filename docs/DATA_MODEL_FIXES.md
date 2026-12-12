# Go-live data model fixes

The ten critical fixes from the December 2026 go-live data model audit (score 62/100). The audit itself is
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

## One primary quotation per lead and division

A lead that wants Furniture and D&W is two deals (Salesforce: two Opportunities under one Account). The primary
quotation is now chosen per lead **and division**: each quote carries a server-owned `primary_division` beside
`primary_lead_id`, and the unique index `uniq_tenant_primary_lead_id` is on `(tenant_id, primary_lead_id,
primary_division)` ("A lead has one primary quotation per division"). The old single-key index is dropped and rebuilt at
start-up (`_drop_outdated_integrity_index`). `_set_primary_quote`, `_ensure_primary_quote`, `_quote_primary_follows_lead`
and **Make primary** work inside the quote's division; a legacy primary with no division keeps its place and is stamped.

Pipelines count one quotation per deal (`lifecycle.deal_key` = `lead_id|division`, `lc.one_per_lead`). Winning a
quotation closes that division only (`lc.closed_deals`): a lead won in Furniture still shows its open D&W quotation. A
lead marked Won/Lost with no won quotation closes the whole lead, as before. The quote context returns `open_in_division`
and `division` beside `open_on_lead`.

## Deletes keep children linked

- **Customers** (`DELETE /customers/{id}`) are refused (409) while leads, quotations, orders, projects, invoices, payments,
  service tickets, D&W surveys or warranties point at them (`CUSTOMER_CHILDREN`, `_customer_delete_guard`, listing what blocks it).
- **Projects** check every child (`PROJECT_CHILDREN`: orders, invoices, payments, POs, vendor orders, challans, tickets,
  site surveys, D&W surveys, warranties, material issued), go to the Recycle Bin, and clear `leads.project_id`. Restoring relinks the lead.
- **D&W surveys** that are quoted are refused (their openings are priced); an unquoted survey goes to the Recycle Bin
  with its openings, and restore puts them back.

## A D&W survey is quoted once

`POST /convert/survey-to-quote/{id}` claims the survey atomically (`quote_id` set only when empty): a second call returns
the existing quotation with `already_quoted: true` (the D&W Survey screen shows a toast). The quote keeps `survey_id`;
each quote line keeps `opening_id` and `survey_id`, carried to order lines (`_ensure_order_items`) and PO lines
(`fulfilment.po_line`). Deleting that quotation puts the survey back to Draft. `GET /dw-surveys/{id}/trail` shows each
opening → quote line → order line.

## Foreign keys are indexed

About forty `(tenant_id, <parent>_id)` indexes were added to `EXTRA_INDEXES` (quotes, projects, sales, payments,
invoices, leads, tickets, POs, challans, warranties …) so every child list and delete guard is an index read.

## Warranties are records

Ticking **Completion** on a project writes one `warranties` row (`_write_project_warranty`; tenant collection; unique
per project): start = completion day, end = start + the division's months, terms text — from Settings
(`GET|PUT /settings/warranty-terms`, key `warranty_terms`; defaults `operations.WARRANTY_DEFAULTS`, 12 months each,
1–120 allowed). Un-ticking keeps it; ticking again does not make a second. Service tickets use the stored record
(`under_warranty`, `warranty_id`). Admin: `GET /warranties`, `GET /projects/{id}/warranty`, `PUT /warranties/{id}`
(Void needs a reason), and `GET|POST /admin/warranties/backfill` for projects completed before this change.

## One CRM model

`backend/api_canonical.py` (`/api/v1/leads|opportunities|accounts|contacts|activities|brands`, collections `crm_*`) was a
second CRM no screen or report reads. It is no longer mounted unless `CANONICAL_CRM_API=1`; HR (`api_hr`, payroll,
leave, attendance), wallets and budget stay. The tenant-isolation script checks the retired routes answer 404.

Tests: `backend/tests/test_data_model_fixes_5_10.py`. What comes next: `docs/END_TO_END_DATA_MODEL.md`.

## Opportunities: one deal per lead and division

Next phase, item 1 (`docs/END_TO_END_DATA_MODEL.md`). Salesforce's Opportunity: a lead is one enquiry, and each division
it wants is one deal. A walk-in who wants Furniture and Madio Architectural Plasters is one lead with two opportunities.

- **Collection** `opportunities` (tenant collection): `lead_id`, `division` (as the quotation spells it) and
  `division_key` (`lc.deal_division`: trimmed, lower case), `deal_key` (`lc.deal_key`: `lead_id|division_key`),
  `customer_id`, `project_id`, `name`, and the fields the deal owns: `status` (Open / Won / Lost), `stage`, `value`,
  `probability`, `owner` + `owner_id`, `expected_close`, `closed_at`, `lost_reason`, `won_quote_id`, plus
  `primary_quote_id` + `primary_quote_no`, `quote_ids`,
  `quote_count`, `open_quotes`. Unique `(tenant_id, lead_id, division_key)` (`INTEGRITY_INDEXES`). Quotations carry
  `opportunity_id` (server-owned: not in the models, a client can't set it).
- **The opportunity owns the deal; its quotations keep it in step.** `opportunities.plan_lead` (pure) works the lead's
  deals out from its quotations, and `server._sync_lead_opportunities` writes them. A deal shows its primary
  quotation's stage, value and owner: the won one, else the deal's primary open one (`is_primary`, else the newest).
  - Won: a quotation of that deal is won. A lead won in Furniture keeps its D&W deal open.
  - Lost: the lead is lost, or nothing is open and a quotation was lost.
  - Won as well when the lead itself is won and no quotation says in which division (the same rule as
    `lc.closed_deals`).
  - `expected_close` is the primary offer's `valid_until`; `closed_at` is the win or loss day (IST dates).
    `won_quote_id` is the won quotation, empty when the lead itself was marked won.
- **When it re-syncs:** every quotation save (`_quote_after_write`), line change (`_refresh_quote_totals` when the total
  moves), Save total, Make primary, Revise, Approve, Convert to sale, lead → quotation, D&W survey → quotation,
  quotation delete and Recycle Bin restore, and every lead save (won / lost / reopened). A quotation moved to another
  lead leaves its old deal, and a deal left with no quotation is removed. A failed sync never fails the save; the
  backfill repairs it.
- **Pipelines read opportunities:** `lc.one_per_lead(open_quotes, closed, opportunities)`. A Won / Lost opportunity
  closes its deal, and an open one counts its `primary_quote_id`. A deal with no opportunity yet, or whose primary the
  caller can't see, is worked out from its quotations as before. Used by the sales dashboard
  (`sales_dashboard.build`) and the Sales Tracker (`analytics.division_tracker`). `primary_division` / `is_primary`
  still choose the primary; nothing on the quotation screens changed.
  - The sales dashboard's quotations now carry `lead_id` and `is_primary`. Before this they were read without them, so
    every option of a lead was counted in the open pipeline.
- **Lead page:** an Opportunities card, one row per division with stage, value and the primary quotation
  (`components/record/OpportunitiesCard.jsx`).
- **Read:** `GET /opportunities` (`?status=&division=&lead_id=`) and `GET /opportunities/{id}` (with its quotations).
  Both need the Quotations view grant, and own / team scope goes by `owner` with the Role's divisions. There are no
  create, edit or delete routes: a deal follows its quotations. A lead with an opportunity is not deleted
  (`_lead_delete_guard`). These are not the retired canonical `/api/v1/opportunities` (`crm_opportunities`, unmounted).
- **Indexes:** `quotes.opportunity_id`, `opportunities.customer_id` and `opportunities.deal_key` in `EXTRA_INDEXES`.
- **Backfill (admin):** `GET /admin/opportunities/backfill` is a dry run that writes nothing. It shows the leads and deals, what
  would be created / updated / removed / unchanged, quotations to link, quotations with no lead (Data check →
  Quotations with no lead puts them on one first) and a sample. `POST /admin/opportunities/backfill` runs the sync for every lead
  that has quotations or opportunities, one company at a time (`_OPPORTUNITY_LOCKS`), and is audited. Running it again
  writes nothing.

Tests: `backend/tests/test_opportunities.py`.

## Payment allocations: which invoice each receipt pays

Next phase, item 2. One receipt can settle several invoices, and one invoice can take several receipts.

- **Collection** `payment_allocations` (tenant collection): `payment_id`, `invoice_id` (empty = money on the order, not
  yet placed on an invoice), `sale_id`, `customer_id`, `amount` (a refund's is negative), `date`, `division` (the
  order's or invoice's), `source` (default / split / backfill), `hint_invoice_id` (the invoice an order receipt named,
  kept for reference), `created_by_id`. Unique `(tenant_id, invoice_id, payment_id)` for rows with an invoice
  (`INTEGRITY_INDEXES`). FK indexes on payment, invoice, sale and customer.
- **Rules** (`backend/allocations.py`, pure):
  - An invoice's paid is what is placed on it, plus its order's unplaced money spread oldest invoice first. The
    unplaced money is the order's stored `paid` less what is placed on its invoices.
  - Outstanding = total − credit notes − paid (`lc.invoice_payment_state`). Invoice `paid` / `balance` / `status`
    stay stored, so Accounts Desk, ageing, payment reminders and P&L read them as before.
  - The order's own `paid` is unchanged, typed-in go-live amounts included (owner's decision, 2026-12-11). The dry
    run lists orders whose `paid` differs from their receipts.
- **Nothing moves until someone splits.** Every new receipt (`_record_receipt`, order payments, split-receipt ledger
  rows) gets one default allocation: on its order when it has one, else on the invoice it names. A receipt with no
  stored allocation (older ones, Tally ingest) counts as that same default. So existing balances don't change.
  `against_invoice_id` stays on the receipt for old readers.
- **Split a receipt:** send `allocations: [{invoice_id, amount}]` on `POST /payments` (checked before anything is
  saved), or use `PUT /payments/{id}/allocations` later (an empty list puts it back on its default).
  - Allowed invoices: the receipt's order's, else the customer's invoices with no order.
  - The parts can't add up to more than the receipt, and none can put more on an invoice than it still owes after
    the other receipts. Otherwise the answer is 400, listing every problem.
  - Any rest of a split receipt stays on its order. Splits take turns per company (`_ALLOCATION_LOCKS`), so the
    checks hold.
  - Reads: `GET /payments/{id}/allocations` and `GET /invoices/{id}/allocations` (placed, from the order,
    outstanding).
- **Delete guards:** a split receipt can't be deleted until it is put back on its order (409 naming the invoices).
  A receipt's default allocation goes with it, and the Recycle Bin restore gives it back by default. An invoice with
  allocations on it can't be deleted.
- **Backfill (admin):** `GET /admin/payment-allocations/backfill` is the dry run. It shows receipts to give a default
  allocation by kind (order / invoice only / on account, which gets none) and orders whose stored paid ≠ their
  receipts, largest gap first. `POST` writes the default allocations, is audited, and running it again does
  nothing. Balances don't move.
- No screen yet: splitting is through the API until the receipt form gets an "Allocate to invoices" step.

Tests: `backend/tests/test_payment_allocations.py`.

## Assets: what was installed

Next phase, item 3. Service tickets point at the item they're about, not just the project.

- **Collection** `assets` (tenant collection): `project_id`, `sale_id`, `order_line_id` (a `sales_order_items` row),
  `unit_no` / `units`, `opening_id` (D&W), `sku`, `description`, `qty` + `unit`, `location` (the opening's room),
  `serial_no`, `installed_on` (IST date), `warranty_id`, `customer_id`, `division`, `status`
  (Installed / Replaced / Removed), `notes`, `created_by_id`. Unique `(tenant_id, order_line_id, unit_no)`
  (`INTEGRITY_INDEXES`). FK indexes on project, sale, opening, warranty and customer, and on `service_tickets.asset_id`.
- **Written when Installation is ticked** (Application for Madio Architectural Plasters; `ops.INSTALLATION_EQUIVALENTS`),
  from the project's order lines (`_project_order_items`; an older order's lines are made first by
  `_ensure_order_items`):
  - Furniture and D&W: one asset per unit for a whole-number quantity up to 50 (each window, each chair).
  - Madio Architectural Plasters: one asset per finished area (line).
  - Quantities in sq ft / metres: one per line.
  - Cancelled lines and lines taken off the order make none (`assets.plan`).
  - Ticking again adds only what's missing. Unticking never deletes.
- **Warranty:** ticking Completion writes the warranty, and the project's assets get its `warranty_id`. Items
  installed after that take it straight away.
- **Service tickets** take an optional `asset_id`, which must be one of the ticket's own project's assets (400
  otherwise). The ticket form has an "Installed item" picker (`components/AssetPicker.jsx`).
- **Routes:**
  - `GET /projects/{id}/assets` (projects view; with a label and ticket count; "Installed items" card on the project
    page, `components/record/AssetsCard.jsx`);
  - `PUT /assets/{id}`: serial, location, notes, status only; the links are server-owned;
  - `DELETE /assets/{id}`: admin, refused while a ticket points at it, kept in the Recycle Bin (`_RESTORABLE`).
- **Guards:** a project or sales order with installed items isn't deleted (`PROJECT_CHILDREN`, `_sale_blockers`).
- **Backfill (admin):**
  - `GET /admin/assets/backfill` is a dry run: projects whose Installation / Application is already ticked, and how
    many items each would get. Nothing is written, not even order lines.
  - `POST` writes them, dated the day the milestone was ticked. It's audited, and running it again adds nothing.

Tests: `backend/tests/test_assets.py`; frontend `AssetPicker.test.jsx`, `record/AssetsCard.test.jsx`.

## Site visits (work orders) with measurements

Next phase, item 4. A trip to a site is a record, with a crew, a time, a check-in and a check-out.

- **Collection** `site_visits` (tenant collection):
  - Number: `visit_no` VIS-YYMM-NNN, given out by `_claim_series_no` and unique in `INTEGRITY_INDEXES`.
  - Links: `project_id`, `lead_id`, `customer_id`, `service_ticket_id`. `division`, `project_no` and `customer`
    come from the project, else the lead.
  - `type`: survey | measurement | install | application | snag | service. A Madio Architectural Plasters
    applicator job is a visit of type "application".
  - Time and crew: `scheduled_at` (IST "YYYY-MM-DDTHH:MM" or a date), `crew` (user ids, staff of this company only)
    and `crew_names`.
  - `status`: Planned → In progress → Done, or Cancelled. Done and Cancelled are final (`site_visits.check_move`).
  - Also `check_in_at`, `check_out_at` (UTC timestamps), `photos` (document ids), `notes` and `created_by_id`.
  - `visited_on` ("YYYY-MM-DD", IST): the day a Done visit actually happened. Visits are often marked done a day or
    more later, so the day is picked on check-out (`visited_on` in the body; else the check-in day, else the planned
    day once it has come, else today) and changed afterwards with `PUT /site-visits/{id}` `{"visited_on": …}` (Done
    visits only, never after today). `check_in_at`, `check_out_at` and `created_at` stay the real times.
    `site_visits.visit_day` is the day a visit is listed, filtered and sorted on (also returned as `visit_day`): a
    Done visit's `visited_on`, or for older Done visits without one their check-in day, else check-out day, else the
    planned day; any other visit's planned day. Nothing is rewritten in the database for older visits. The visits
    page shows "Visited on" with a date box on each Done visit.
- **Child collection** `measurements`: `visit_id`, `opening_id` (a D&W opening of the visit's project, checked) or
  `area_name`, `w` / `h` in mm, `sqft` (worked out from the sizes, else as typed), `notes`.
- **Link, don't replace:** `site_surveys.visit_id` and `dw_surveys.visit_id` point at their visit
  (`POST /site-visits/{id}/link-survey`, same project only, one visit per survey). D&W openings reach the survey
  visit through their survey.
- **Routes:**
  - `GET /site-visits`: by project, lead, crew (user id), status, type and an IST date window. This is the calendar
    / list, Service → Site visits `/service/visits` (`pages/SiteVisits.jsx`), with check-in / Done buttons.
  - `GET /site-visits/{id}`: with its measurements and linked surveys.
  - `POST`, `PUT`, `POST …/check-in`, `POST …/check-out`, `POST …/measurements`, `DELETE /measurements/{id}`.
  - `POST /service-tickets/{id}/visits` books a service visit, and the ticket's visit date follows when it had none.
  - Project page "Site visits" card with "Plan a visit" (`components/visits/SiteVisitsCard.jsx`).
  - Rides the projects grant; a visit with only a lead rides the leads grant. Project visibility applies.
- **Guards:**
  - A visit with measurements or a linked survey isn't deleted (409; cancel it instead). Others go to the Recycle
    Bin (`_RESTORABLE`).
  - A project or lead with visits isn't deleted.
- **Indexes:** project, lead, customer, ticket and crew on visits; visit and opening on measurements; `visit_id` on
  both survey collections.
- **Backfill (admin):** `GET /admin/site-visits/backfill` is the dry run: surveys with no visit. `POST` gives each one
  Done visit dated its survey day (D&W → measurement, else survey; crew name from the surveyor) and links it. The
  run id is returned and audited. `POST /admin/site-visits/backfill/undo {run_id}` takes the run's visits out again,
  keeping any that have gained measurements.

Tests: `backend/tests/test_site_visits.py`; frontend `pages/SiteVisits.test.jsx`, `visits/SiteVisitsCard.test.jsx`,
`lib/siteVisits.test.js`.

## Finish selections for Madio Architectural Plasters

Next phase, item 5. The customer approves a finish before the order is made.

- **Collection** `finish_selections` (tenant collection): `project_id`, `quote_id`, `sample_id` (Sample Library),
  `customer_id`, `division` (MAP), `shade`, `code`, `texture`, `sheen`, `area_name`, `area_sqft`, `notes`, and
  `status` Proposed | Approved | Rejected with `approved_by_customer` (name), `approved_at`, `approved_by_id` (staff),
  `approval_photo` (document id) and `rejected_reason`.
  - Only on a Madio Architectural Plasters project. A quotation must be the project's own, and a sample must be in
    the library.
  - Changing the shade / code / texture / sheen / area of an Approved or Rejected finish puts it back to Proposed:
    the customer approved something else (`finishes.clean`).
- **Sample Approval:** ticking that milestone needs at least one Approved selection on the project (400 otherwise).
- **Order lines:** quotation lines take `finish_selection_id` (`QuoteLineBase`), and it is copied to the order's
  `line_items` and `sales_order_items`. Converting a Madio Architectural Plasters quotation (Convert to sale and the
  approve pipeline, `_generate_sales_order_and_project` → `_check_finishes_for_order`) is refused with 409 while a
  line has no finish, names one of another project, or names one not Approved. A quotation with no lines needs one
  Approved finish on it or its project. An order already made is never re-checked.
  - Company setting `finish_selection.required` (on by default; admin `GET|PUT /settings/finish-selections`) can
    switch the order rule off, for example during the first weeks.
- **Routes** (projects grant, project visibility):
  - `GET /finish-selections` (`?project_id=&quote_id=&status=`), `POST`, `PUT /finish-selections/{id}`;
  - `POST …/approve` (customer's name required, photo optional) and `POST …/reject`;
  - `DELETE`: refused while a quotation or order line names it, else to the Recycle Bin.
- **Screen:** a "Finish selections" card on Madio Architectural Plasters project pages (add, approve with the
  customer's name, reject), `components/finishes/FinishSelectionsCard.jsx`. Choosing the finish on a quotation line
  is API-only for now (`finish_selection_id` on `PUT /quote-lines/{id}`).
- **Guards and indexes:** a project with finish selections isn't deleted. FK indexes on project / quote / sample,
  and on `quote_lines` / `sales_order_items.finish_selection_id`.
- **Backfill (admin):** `GET /admin/finish-selections/backfill` is the dry run: Madio Architectural Plasters finish
  samples made for a project with no selection yet. `POST` makes one each, carrying the sample's approval (Approved,
  with the name it was made for / Rejected / else Proposed). It's audited, and running it again adds nothing.

Tests: `backend/tests/test_finish_selections.py` (and the MAP milestone test in `test_delivery_golive.py` now approves a
finish first); frontend `finishes/FinishSelectionsCard.test.jsx`.

## Timeline events: one timeline store

Next phase, item 7. A record's timeline is stored as rows. It is no longer only assembled each time from five places.

- **Collection** `timeline_events` (tenant collection): `entity` (lead | quote | project | sale | vendor_order),
  `entity_id`, `division`, `kind` (note | remark | stage | call | task | whatsapp; visit and email are reserved),
  `at`, `by`, `by_user_id`, `summary`, `text`, `ref_id` (the call / task / WhatsApp message id), `source_key` (the
  item's id on the timeline), `meta`, `created_at`, `synced_at`.
  - Unique `(tenant_id, entity_id, entity, source_key)` (`INTEGRITY_INDEXES`). Indexes on `entity_id` and `ref_id`.
- **Written from the sources** (`timeline.derive`: the same items `activity.py` always showed), by
  `_sync_timeline(entity, record)`, which writes only what changed and removes rows whose source is gone:
  - when a note is added (`POST /log/{entity}/{id}`);
  - when a call or task is saved (`make_crud` after-write on `calls` / `tasks`: the lead / quotation / project it
    names);
  - by the admin backfill;
  - each time the timeline is opened, so a writer that doesn't write through yet (WhatsApp inbound, automatic
    follow-up tasks, stage moves) is caught up before it is read.
- **The Activity timeline reads the store:** `GET /activity/{entity}/{id}` reads the rows (`timeline.assemble`), in
  the same response shape (`items`, `upcoming`, `counts`). The screens don't change.
  - The caller's grants are applied to the stored rows exactly as before: calls only as far as the calls grant and
    own / team scope open them, tasks only as far as the tasks grant and personal visibility do (both by
    `_context_records` on the rows' ids), WhatsApp only with the Inbox grant.
  - A test proves that stored rows give the same timeline as building it from the sources.
- **Not touched:** the `activities` audit log.
- **Backfill (admin):** `GET /admin/timeline-events/backfill` is the dry run: leads / quotations / projects, how many
  already have rows, rows stored. `POST` writes every one's rows. It's audited, and running it again rewrites
  nothing.
- **Follow-ups:** write-through from the remaining writers (stage moves, WhatsApp, system tasks) so the read no longer
  needs to sync first; `visit` rows from site visits; customer and ticket timelines.

Tests: `backend/tests/test_timeline_events.py`.

## Schema validators: the database checks a record's shape

Next phase, item 8. MongoDB `$jsonSchema` validators (validationLevel **moderate**, validationAction **error**) on
twelve collections:

- customers, leads, quotes, sales, projects, payments, invoices;
- warranties, opportunities, payment_allocations, assets, site_visits.

**One rule list** (`backend/validators.py` `RULES`) gives three things that can't drift apart:

- the schema (`schema`, `command`);
- a plain query for stored rows the schema would refuse (`failing_filter`);
- the same check in Python (`problems`).

A test proves the query and the Python check agree.

| Collections | Rules |
|---|---|
| All twelve | `tenant_id` must be non-blank text. |
| Warranties, opportunities, payment allocations, assets, site visits (the next phase's own) | `division` must be text. The parent must be non-blank text: `project_id`, `lead_id`, `payment_id`. |
| Site visits | `project_id` and `lead_id` may be missing or null, otherwise text (a visit hangs on a project or a lead). |
| Customers, leads, quotes, sales, projects, payments, invoices (the older core collections) | `division` and parent ids may be missing or null, otherwise text. They aren't required: invoices have no division field yet, and the Recycle Bin and contact-dedupe undo put older records back as they were. A full-suite run with every write checked showed exactly those paths would break. |

**Start-up** (`ensure_validators`, next to `ensure_integrity_indexes`):

- For each collection it counts the stored rows that would fail, across every company. It reads only a count, because
  a validator covers the whole collection.
- If any row would fail, the validator is **held back** (state `skipped`), never forced.
- Otherwise it is put on with `collMod`, or the collection is made with the validator when it doesn't exist yet.
- A database that refuses validators is reported as `error`, and start-up carries on.

**Admin → Data check → Record shape rules:**

- `GET /admin/validators` shows each collection's rules, state and reason. It also lists **this company's** failing
  rows: their count, the first 20 ids, and what is wrong with each.
- Only the platform owner sees the count across all companies. Another company's ids are never listed.
- `POST /admin/validators/check` runs the start-up step again after the rows are fixed. It's audited.

**Follow-ups:**

- Give invoices a `division` (from their order).
- Require `division` on the core collections once their stored rows pass and the restore paths fill it.

Tests: `backend/tests/test_schema_validators.py`, plus the Data check panel test.

## Vendor orders in purchase_orders

Next phase, item 6. Everything bought from a vendor is in one collection, `purchase_orders`. Each row's `type` says
which kind it is: `"purchase"` (a PO) or `"vendor_order"` (what used to be a `manufacturer_orders` row). A vendor order
keeps its id and repeats it in `manufacturer_order_id`, so every link stays valid, including
`purchase_orders.manufacturer_order_id`, `vendor_rfqs.manufacturer_order_id`, recent views and Recycle Bin copies.

**How the code reaches it** (`backend/po_store.py`): `server.db` is `po_store.merged(...)`.

- `db.manufacturer_orders` / `db["manufacturer_orders"]` reads and writes purchase_orders rows with
  `type: "vendor_order"`. Every filter gets the type, and every insert is stamped with it and the alias.
- `db.purchase_orders` sees the POs only. A query that names `type` itself decides for itself.

So nothing that reads either kind changed:

- the vendor-order and PO screens and APIs (`/manufacturer-orders`, `/purchase-orders`);
- Deal and Company P&L (`finance_lineage.counted_mos` still sees POs and vendor orders apart, so a vendor order
  costed through its committed PO counts once);
- Recycle Bin, go-live reset, CSV, relations, Tally and analytics.

`db.raw` is the plain database, used by the migration only.

**Proof:**

- The whole backend suite runs on the merged layout: `tests/conftest.py` gives every mock database the same wrapper.
- `tests/test_po_store.py` runs the Company P&L (statement, by division, monthly series) and both lists on the old
  layout, migrates, and runs them again on the new one. They are identical, and each company still sees only its own.

**Migration** (`po_store.migrate`):

- It copies `manufacturer_orders` rows into purchase_orders. **The originals are left as they are**, as the backup.
- It runs at start-up before anything reads vendor orders, and again 15 minutes later. During a deploy the old server
  can still save a vendor order. The second pass refreshes a copy from its changed original **only while nobody has
  changed the copy**. If both changed, the copy (the live one) is kept and the id is reported.
- An id already used by a PO is reported and never overwritten. A stray `po_no` on an old vendor order moves to
  `po_ref`, so it can't take a PO's number. A copy the database refuses (a unique rule) is reported, not fatal.

**Admin routes** (this company only):

- `GET /admin/vendor-orders/merge` is the dry run, plus a check: originals vs merged rows, ids not yet moved, and
  vendor-order cost before GST on both sides. It is shown on Admin → Data check → "Vendor orders kept with purchase
  orders".
- `POST` moves what is missing. It's audited.

**Rollback:**

1. `POST /admin/vendor-orders/merge/copy-back` writes the company's vendor orders, as they are now, back to
   `manufacturer_orders`. It's audited.
2. Then deploy the previous version.

**Follow-up:** once production has run on this for a while, the old `manufacturer_orders` collection can be archived
(after a backup). The `/manufacturer-orders` API paths and screen names stay as they are.

Tests: `backend/tests/test_po_store.py`, plus the Data check panel test.
