# Architect 360 (the architect record page)

Clicking an architect (Contacts → Architects, or the architect on a lead's Details) opens `/architects/:id`
(`frontend/src/pages/ArchitectPage.jsx`), a Lightning record page built on `components/record/RecordPage.jsx`
(see `docs/RECORD_PAGES.md`). It answers "what has this architect brought us, and what do we owe them?".

Data: `GET /api/architects/{id}/context` (`server.architect_context`, sums in `backend/architect_360.py`).

## What belongs to an architect

| Record | Linked when |
|---|---|
| Walk-in | `visitors.reference_id` is the architect |
| Lead | `architect_id`, or a Reference linked to the architect (`reference_type: "architect"` + `reference_id`) |
| Quotation | the same two links, or made from one of those leads (`lead_id`) |
| Order | made from one of those leads / quotations (`lead_id`, `quote_id`) |
| Project | its own `architect_id`, or made from one of those leads / quotations / orders |
| Invoice, customer payment | against one of those orders (`sale_id` / `against_sale_id`; invoices also by `lead_id`) |
| Meeting, task | `architect_id` |
| OC payment | `commission_payouts` with `payee_type: "architect"`, for this architect (`payee_id`), for one of their projects, or, naming no project, the architect's exact name |
| Referred customer | the customer (or, unlinked, the phone / name) on any of their walk-ins (not the architect's own visits), leads, quotations, orders |

Walk-in type (for footfall): the walk-in's own `visit_type` when it has one (`architect` / `with_architect` /
`architect_referral`), else `visit_kind: "architect"` = **Architect themselves**, `architect_came` = **Visitor with
Architect**, otherwise **Referred by Architect**.

## Access

- The page needs Architects view. Each list appears only when the person's Role opens that module, with its own /
  team scope and divisions applied (`_context_records`), so every number counts exactly the records the person can open
  ("Counts cover the records you can open").
- Projects follow the Projects list's own scope (`_projects_scoped`: own / team = projects the person takes part in plus
  unassigned ones) and lose costing / incentive / petty-cash budget without the project-money grant (`_shape_project`).
- Customer payments need Sales view. A referred customer links to the customer page only with Customers view (else it
  shows by name).
- OC payments (numbers, tab, side card) need the Incentives (`commissions`) view grant; without it the response carries
  `payouts: null` and no `oc_*` totals. With it, each OC payment also carries its order (`sale_no`), customer,
  division, `collected`, `due_so_far`, `paid_out` and `payable_now` (same figures as Incentives → Referral shares),
  totals add `oc_due_so_far` and `oc_payable_now`, and `can_approve_payouts` (Incentives approve) shows the
  Approve / Mark paid button on the OC tab.
- Linking uses the company's own ids only (`tenancy.scope`); nothing crosses companies.

## The page

- Highlights: type, firm, phone, relationship owner, walk-ins, leads, quoted, sales, OC pending.
- Tabs: **Overview** (footfall by type; customers, leads won / lost / open, quotations and open value, sales, received
  and balance, projects, walk-in → lead and lead → order conversion, quotation win rate; OC earned / paid / pending;
  by division), **Walk-ins**, **Customers**, **Leads & quotations**, **Sales** (orders, invoices, customer payments,
  projects), **OC payments**, **Details** (with birthdays / special dates), **History** (meetings, tasks, the trail).
- Side: referred customers, leads, quotations, orders, projects, OC payments, latest walk-ins, meetings & tasks,
  invoices, files.
- Actions: Call, WhatsApp, Edit (opens the Architects form, `/architects?edit=<id>`), New meeting.

Lead won = the workflow's won stage, or an order made from it (directly or through its quotation). Cancelled orders and
invoices are left out of the money. OC paid = status `Paid`; pending = Earned + Approved.
