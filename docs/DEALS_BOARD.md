# Deals board (2026-12-14)

**Where:** Sales app → Quotes strip → **Deals board** (`/deals`, `frontend/src/pages/Deals.jsx`). Read with the
Quotations grant, the same one `/opportunities` already used, so nobody needs a new permission.

## What it shows

One card per **deal**: an opportunity, which is one lead and one division (`backend/opportunities.py`,
docs/DATA_MODEL_FIXES.md "Opportunities"). A customer with three quotations for the same sofa is one card, worth its
**primary** quotation. The old board, which drew one card per quotation and so counted options twice, is still there as
**Quotation board** (`/pipeline`).

- Columns are the company's quotation workflow (Admin → Workflows). Each column shows its deal count, the total value,
  and the **weighted** value (each deal's value times its probability: the deal's own probability when the rep set one,
  else the stage's default).
- A card shows the customer, division, value, probability, owner, expected close date and, when the deal has more than
  one quotation, an "N quotations" badge.
- Filters: Open / Won / Lost (Open by default), division, owner. Board or list view; on a phone, a stacked list.
- Open a card to see the deal's quotations, open any of them, and **Make primary** on another open one.
- A lead with no quotation has no deal yet and stays on the Leads board (the empty state says so).

The board counts each deal at its primary quotation, the same rule the Sales dashboard's open pipeline uses
(`lc.one_per_lead` with opportunities), so an alternative quotation is never added on top. The dashboard also applies its
own date range, so the two totals agree only over the same deals.

## Moving a deal

A deal has no stage of its own: it follows its primary quotation. So dragging a card calls

- `POST /api/opportunities/{id}/stage` `{stage, lost_reason?, lost_note?}`, which saves the **primary quotation** with
  the new stage through the ordinary quotation save (`_QUOTE_CRUD["update"]`). Every rule a save from the quotation page
  has applies: the quotation's own owner scope and division, stage rules, the "Why was it lost?" question
  (`400 lost_reason_required`, answered by sending `lost_reason` / `lost_note`), stage automations and the activity log.
  The deal then re-plans from its quotations (`_sync_quote_opportunity`). A Won or Lost deal can't be dragged (400).
- `POST /api/opportunities/{id}/primary` `{quote_id}` runs the quotation's own Make primary
  (`POST /quotes/{id}/make-primary`), so only an open quotation of that deal can be chosen.

Both answer 404 for a deal outside the caller's own / team scope, like every other record.

Tests: `backend/tests/test_deals_board.py`, `frontend/src/pages/Deals.test.jsx`.

## How Salesforce and Dynamics do it

| | Salesforce | Dynamics 365 Sales | MADIO |
|---|---|---|---|
| Board of deals | Opportunities list in **Kanban** view, grouped by Stage, column totals by Amount | Opportunity **Kanban** (Opportunity view), by sales stage or status, column totals | Deals board, by quotation workflow stage |
| Several quotes on one deal | Many quotes per opportunity; **Start sync** picks the one whose lines and amount the opportunity shows | Many quotes per opportunity; activating / winning a quote closes the opportunity | Many quotations per deal; **Make primary** picks the one the deal counts |
| Drag a card | Changes the opportunity's Stage; required fields and validation rules still run | Changes the stage / status reason; business rules still run | Saves the primary quotation at the new stage; every quotation rule still runs |
| Lost reason | Closed Lost can require a Loss Reason (validation rule) | Close as Lost dialog with a status reason | "Why was it lost?" from the Master Data list |
| Weighted value | Expected Revenue = Amount × Probability, shown on the opportunity | Weighted revenue on the pipeline chart | Weighted value per column, from the deal's or the stage's probability |

What we took: Salesforce's model (opportunity with a synced quote, Kanban by stage, expected revenue) fits a showroom
that quotes several options per enquiry best. What we left out for now: Salesforce's per-column "Amount" summary
picker and Dynamics' business process flow bar on the card; the quotation page already shows its own stages.

## Time in stage

Each open deal shows how long it has sat in its current stage ("5d in stage"), against the days the company expects
a deal to spend there; past that it reads "3d over" in red, the column header counts the late deals, and **Over
time** shows only those. The days count from when the primary quotation entered its stage (`stage_entered_at`,
written on every stage change), else its last stage-history entry, else when it was revised or made.

- Expected days: an admin sets them on the board (**Expected days**), one number per open quotation stage, saved in
  settings `deal_stage_days` (`GET` / `PUT /api/deals/stage-days`, admin only to change). A stage without a number
  uses the defaults in `backend/stage_timing.py` (New 3, Qualified 5, Quoted 7, Negotiation 10, others 7).
- `GET /api/opportunities` adds `stage_since`, `days_in_stage`, `expected_days` and `over_by` to each open deal.
  Nothing is stored on the deal, so changing a number takes effect at once.

| | Salesforce | Dynamics 365 Sales | MADIO |
|---|---|---|---|
| Time in stage | "Days in stage" / Stage Duration on the opportunity; Kanban card alerts for stale deals | Business process flow shows time in the active stage; SLAs warn when a stage runs long | Days in stage on every card and list row |
| Expected time | Path guidance per stage; alert rules set by admin | SLA / timer per stage | Expected days per stage, set by an admin |

Tests: `backend/tests/test_deals_board.py` (Time in stage), `frontend/src/pages/Deals.test.jsx`.
