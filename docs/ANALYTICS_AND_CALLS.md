# Analytics hub and Call Log

## Call Log (`/calls`)

Reps log every call as they make it: phone number, name, optional company and
division, call type (Cold call / Follow-up / Inbound), one tap for the outcome
(Interested, Callback, Not interested, No answer, Busy, Wrong number), notes,
and a callback date when the outcome is Callback.

- **Convert to lead** (shown for Interested / Callback) creates a lead with
  source "Cold Call", owned by the caller, through the same normalizer,
  workflow stage check and automations as the Leads screen. If a lead with that
  phone already exists, the call is linked to it instead. Converting twice is
  safe.
- The caller, the date and `lead_id` are set by the server. A client can't
  forge them.
- Permissions: the `calls` module (view/create/edit/delete, own/team/all
  scope), like leads. Collection `calls` is tenant-scoped.

API: `GET/POST /api/calls`, `PUT/DELETE /api/calls/{id}`,
`POST /api/calls/{id}/convert`. List filters: `division`, `outcome`,
`by_user`, `call_type`.

## Analytics (`/analytics`)

One screen, one filter row (date presets, including the Indian financial year,
a custom range and division), five tabs. Every KPI compares against the
same-length period immediately before.

| Tab | KPIs | Charts and tables |
|---|---|---|
| Sales | Sales value, orders, average order, collected, outstanding | Value over time, by rep, by division, top customers |
| Leads | New leads, won, win rate, still open, lead value | New vs won over time, stage funnel (uses stage history), by source, by owner, why leads were lost (docs/LOST_REASONS.md) |
| Calls | Calls, calls/day, connect rate, interested, converted, call → lead rate | Connected vs not over time, outcomes, by caller |
| Attendance | Present today, staff, days present, average hours/day, check-ins outside the site, missing check-outs | Present vs absent over time, per-person table |
| Vendors & Projects | Vendor orders placed, open orders, value in production, owed to vendors, active and overdue projects | Orders by status, projects by stage, top vendors, projects past their target date |

### Overview, Collections, Expenses, Follow-ups, Projects (`backend/analytics_plus.py`)

The same hub, five more tabs, for looking at the whole business and planning from it. Every KPI compares with the
period just before, except Projects (a snapshot of today).

| Tab | KPIs | Charts and tables |
|---|---|---|
| Overview | Walk-ins, new leads, quotations, orders, sales value, collected, spent, collected less spent | Orders, money in and money out side by side over time; walk-in → lead → quotation → order → fully paid funnel and how many move on at each step |
| Collections | Collected (receipts less refunds), receipts, average receipt, paid share of this period's orders, outstanding now, customers owing | Collected over time; outstanding by age of the order (0–30 / 31–60 / 61–90 / over 90 days); customers owing most; by mode, stage of payment, division and who received it |
| Expenses | Spent, entries, on projects, overheads, vendor payments with no PO, largest category's share | Spent over time (projects vs overheads); by category with the change against the period before; by kind, wallet and project; the largest entries |
| Follow-ups | Due, done on time, overdue now, due today, due in 7 days | Done on time / late / not done over time; by person; how long overdue ones have waited; overdue list; open leads with no follow-up planned |
| Projects | Active, past target date, due in 14 days, value of active projects, still to collect on them | By stage and by division; the ones that need attention |

- **Money out** is the same set the company P&L counts: approved Cashbook cash-outs (the vendor payments a PO already
  carries are not counted twice, `finance_lineage.costed_elsewhere`) and approved petty cash. Money in is `payments`
  (In, less Refund; Out is never a receipt). Cancelled orders are not owed.
- **Follow-ups** are tasks with category "Follow-up" (the system makes one per lead from its follow-up date) or tasks
  about a lead or a quotation. A task due today and not yet done is not counted as missed. Tasks stay personal: outside
  the administrator account a person sees only their own.
- **Who sees what:** like Sales, Overview / Collections / Follow-ups / Projects follow the Role's `analytics` scope
  (own / team / all). Spending (the Expenses tab, and the Spent figures on the Overview) needs a Cashbook or Invoices
  grant over all records, as the company P&L does; otherwise the tab is hidden and the Overview leaves spending out.

**Who sees what** (`GET /api/analytics/hub/{tab}?start&end&division`):

- Sales, leads and calls follow the caller's role scope on the `analytics`
  module: own → their records, team → their team's, all → everyone's. Admins
  see everything.
- Attendance: admins see everyone; anyone else sees only themselves (same rule
  as `GET /attendance`). No GPS coordinates or selfies are returned.
- Vendors & Projects: admins only, because vendor names are admin-only
  elsewhere.

Aggregation is in `backend/analytics.py` (pure functions, tested in
`tests/test_analytics.py`). Legacy dates go through `lifecycle.parse_date`,
money through `lifecycle.money`, so corrupt amounts are dropped. Charts follow
the data-viz rules: one axis per chart, validated categorical colors, an
ordinal ramp for the funnel, and a table view on every chart.

## Roll-out notes

- **Existing roles** stored in the database don't include the new `calls` and
  `analytics` modules. Admins can use both straight away. For anyone else,
  grant them in Role Manager (role-based accounts) or add the page to the user
  (legacy page-based accounts).
- **Module list:** tenants that saved a module list in Business Settings before
  this release see the new modules switched on (`seen_modules` tracking), and
  can switch them off there.
- **Attendance hours:** the check-out bug that stored `duration_min = 0` is
  fixed. Analytics recomputes hours from the check-in and check-out times, so
  older records also show correct hours.
- **Removed:** the Requirements → Configurator screens. Old documents in the
  `requirements` and `product_configs` collections are left in Mongo, unused.

## Sales Tracker (division tracker)

MADIO's *Paints Sales Tracker* workbook, rebuilt from CRM records for any
division (MAP first): Overview → **Sales Tracker** (`/sales-tracker`,
`frontend/src/pages/SalesTracker.jsx`), `GET /api/analytics/tracker?division=&start=&end=`
(defaults to the current financial year), aggregation in
`analytics.division_tracker`. It rides the `analytics` grant and its
visibility (admins: everything; others: their own / team's records).

| Workbook sheet | CRM source |
|---|---|
| Dashboard KPIs | Total pipeline = open quotes (Pending + Active); confirmed revenue, advance, balance, collection rate from sales; total sft from the sold quotes' lines |
| Pipeline | quotes dated in range. Category: Won (has a sale, or a won stage), Lost (Lost/Expired), Active (Negotiation, a follow-up/visit/sample/design stage, or any follow-up log), else Pending. Next step = latest follow-up note; priority = confidence |
| MAP Sales register | sales dated in range (Cancelled excluded): value, sft, advance, balance, collected % |
| Site Schedule | projects running in range: applicator = `assigned_engineer`, start/target (or completion) date, days, sft, stage; overdue flagged |
| Weekly Log | quotes sent, quote follow-ups, orders confirmed and calls, with ISO week number; weekly roll-up |
| Monthly Summary / Quarterly Report | quoted vs confirmed, conversion, advance, balance, collection rate, sft by month and by FY quarter (Apr–Jun = Q1); top open prospects |
| (Dashboard) Why quotations were lost | the Lost quotes in range grouped by `lost_reason`; expired offers as "Offer expired", older ones as "Not recorded" (docs/LOST_REASONS.md) |

Every table downloads as CSV.

## Walk-ins tab (Navaki walk-ins)

`GET /api/analytics/hub/walkins`, `analytics.walkins_summary`.
- It covers the Visitors book in the chosen range, scoped like Leads: own or team by attend person, all for admins.
- It can be filtered by division.

A walk-in counts as **through Navaki** when any of these holds:
1. it is tagged `referred_by: Navaki`;
2. its Reference says Navaki;
3. its phone is on a Navaki referral lead (source or reference Navaki), so a referral who walks in later counts
   too.

How visits are tagged:
- The go-live load tags walk-ins who are on the Navaki sheet, instead of skipping them.
- For data loaded earlier, Admin → Go-live Data → **Tag Navaki walk-ins** re-reads the Enquiry book and tags them,
  changing nothing else. A walk-in already tagged with another referrer is left alone.

The tab shows:
- KPIs: walk-ins, through Navaki, Navaki share, Navaki → quoted, → ordered, order value.
- Walk-ins and Navaki walk-ins by period.
- Where walk-ins came from (Navaki, Architect, Direct walk-in, or the Reference text), each with quoted, ordered,
  order rate and value.
- The list of Navaki walk-ins.

"Quoted" and "ordered" mean a quotation or order for the same customer card (or phone), dated from a week before
the visit onwards. Cancelled orders don't count.


## Calls on the deal (2026-12-06)

A call is tied to the deal it is about, so the lead, its quotations and its walk-in show it and the lead's progress
(Going cold, follow-ups) counts it. Calls carry `lead_id`, `quote_id`, `visitor_id`, set when the call is logged
(`server._link_call`, run by `normalize_call` on create; kept on edit):
- "Log a call" on a lead's or quotation's timeline sends that lead / quotation (a quotation also gives its lead);
  a named record must exist in the company (400 otherwise).
- Otherwise, from the number: its newest **open** lead, its newest walk-in (never an architect's own visit), and the
  lead's quotation when it has exactly one (two or more: not guessed).
- Nothing is created: a call with no open lead still shows "Convert to lead".
- Call Log rows show Walk-in ✓ / Lead → / Quote → for what the call is linked to; a quotation's timeline also
  shows calls filed against it (`quote_id`).
Tests: `backend/tests/test_calls.py`.
- **Log a call fills itself** (Call Log form): typing a full number calls `GET /calls/lookup?phone=` (`server.call_lookup`, same
  rules as `_link_call`, writes nothing; each part only from lists the caller may view) and fills the empty Name, Company or
  area and Division from the customer / lead / walk-in, sets `customer_id`, and shows "This call will be linked to: Walk-in
  date · Lead · stage · Quotation AF-…". Typing a name (no number yet) lists matching customers and walk-ins (the Log
  Visitor search); picking one fills the number. Tests: `backend/tests/test_calls.py`, `frontend/src/pages/Calls.test.jsx`.

## Follow-up from the call (2026-12-06)

Log a call books the next step in the same form:
- **Follow up:** None / Tomorrow / In 3 days / Next week / a date. The outcome suggests one until the caller picks
  (Interested 3 days; Callback, No answer, Busy tomorrow; others none). Saved as the call's `follow_up_date`
  (Callback also keeps `callback_date`); `server._call_follow_up` (after_write, once per call, `task_id`):
  on an open lead the lead's `follow_up_date` moves and its one Follow-up task follows (`_sync_lead_followup_task`:
  Tasks, Lead Follow-ups, Daily Planner); otherwise a "Call back <name>" task (category Sales) for the caller,
  tied to the customer, with the call's notes. Editing a call never books another.
- **Quick notes:** tap-to-add chips from Master Data → Lists "Call Log quick notes" (`call_notes`; defaults: sent
  catalogue on WhatsApp, will visit the showroom, wants a quotation, site visit needed, budget discussed, call after a
  week, bought elsewhere), joined with "; ".
- Call Log rows show "Follow up <date> · Task →". Tests: `backend/tests/test_calls.py`, `frontend/src/pages/Calls.test.jsx`.
