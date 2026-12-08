# Record pages

A record opens on its own page laid out like a Salesforce Lightning record page.
The layout is one shared component, `frontend/src/components/record/RecordPage.jsx`:

- **Highlights panel**: object tile, object name, record title, action buttons, and a row of key fields.
- **Path**: the record's stage (`StagePath`, driven by the company's workflow) with banners under it
  (approvals, lost reason).
- **Tabs** in the main column (the open tab is kept in `?tab=`): a page passes `[{id, label, count, content}]`.
- **Related lists** in the side column: `RelatedCard` (any content) and `RelatedRecords` (linked records drawn
  with `ContextRecords` `GROUPS`, first 4, "View all" opens the Related tab). `DetailSection` draws a Details
  section as a two-column label / value grid.
- Styles: `.rec-*` in `index.css`, built from the shared colour tokens so the page reads right under every shell.

## Leads (the first page using it)

`/leads/:id` (`pages/LeadPage.jsx`) reads `GET /api/leads/{id}/context`: the lead (read as the Leads list may:
hide rules, own / team scope, Role divisions; anything else is 404), its customer, and the quotations, orders,
projects, invoices, vendor POs, tasks (`ref`), calls and walk-ins (`converted_lead_id`) that came from it, each
only when the person's Role opens that module, plus the activity timeline.

- Tabs: **Activity** (the activity timeline, `ActivityTimeline`: notes, calls, tasks, WhatsApp, stage changes; see `docs/ACTIVITY_TIMELINE.md`; then the history), **Details** (every field, custom
  fields, remarks added through the lead's own `PUT`, system dates), **Related** (all linked records and the
  shortlist).
- Side: Customer, Quotations (with New), Projects, Orders, Calls, Showroom visits, Files.
- Actions: Call, WhatsApp, Edit (opens the Leads form via `/leads?edit=<id>&back=1`, which returns here),
  Create quotation, Start project.
- Old links `/leads?open=<id>` go to the page. The list's name and board cards open it too; the old
  timeline dialog is gone.

## Quotations

`/quotes/:id` (`pages/QuotePage.jsx`) reads `GET /api/quotes/{id}/context`: the quote as the workspace reads it, the
lead, customer, order, project, invoices and vendor POs connected to it, the deal's money and its versions. Tabs:
Line items, Activity, Versions (with compare), Details, Related. Details in `docs/QUOTATIONS.md` "Record page".

## Sales orders

`/sales/:id` (`pages/SalesOrderPage.jsx`) reads `GET /api/sales/{id}/context`: the order (Salesforce Order) with its
quotation, lead, project, invoices, payments, vendor POs, delivery challans and money. Details in `docs/SALES_ORDERS.md`.

## Architects

`/architects/:id` (`pages/ArchitectPage.jsx`) reads `GET /api/architects/{id}/context`: the architect 360 (walk-ins by
type, referred customers, leads, quotations, sales, OC payments). Details in `docs/ARCHITECT_360.md`.

To give another object a record page, build its page from `RecordPage` the same way and add a
`/<object>/{id}/context`-style read that applies that module's own scope.
