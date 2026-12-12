# Sales order record page

A sales order has its own Lightning record page, like a Salesforce **Order**: `/sales/:id` (`pages/SalesOrderPage.jsx`).
The order number in the Sales Register opens it, and so do the order links on the quotation, project, vendor order,
wallet and customer / project related lists (`ContextRecords` `GROUPS.sales`). Decided by jags 2026-12-08.

## What it shows

- **Highlights:** stage, order value, received, balance, still to invoice, delivery status, who sold it.
- **Path:** the order's workflow stages (entity `sale`: Confirmed → In Progress → Delivered → Completed / Cancelled);
  moving it is a normal `PUT /sales/{id}` (Sales edit), so stage rules and automations run as on the list.
- **Actions:** Record payment (Outstanding grant, while a balance is left), Tax invoice (`POST /invoices/from-sale/{id}`, then the Invoices list opens searched for that invoice: `/invoices?q=<no>`),
  Delivery challan, open the quotation.
- **Tabs:** Order products (the lines as sold), Related (delivery challans, invoices, payments, vendor POs, vendor orders,
  tasks), Activity (notes and tasks on the order: `ActivityTimeline` entity `sale`), Details, History (the activity trail).
- **Side:** customer, quotation, project, lead, Contacts (`ContactRolesCard` entity `sale`), Expenses (`ExpensesCard`
  entity `sale`), vendor POs, vendor orders, invoices, files (`AttachmentPanel` entity `sale`).

## The read: `GET /api/sales/{id}/context`

`server.sale_context`. The order opens with `_sale_or_404` (Sales view, own / team scope, divisions); another company's
order or one outside the person's scope reads as not found.

- Related records come through `_context_records`, so each list follows that module's own grant and scope: quotation
  (`quote_id`), lead (`lead_id`), projects (`sale_id` or the order's `project_id`), invoices / vendor POs / vendor
  orders (`sale_id`), payments (`against_sale_id`), tasks (`ref_type` sale).
- Delivery challans ride the Sales grant (`_dc_of_sale`); the signed-copy photo address never leaves the server
  (`has_proof` instead).
- Landing prices (`QUOTE_LINE_COST_FIELDS`) are taken off the lines and POs for people who may not see them.
- Money: value, GST in it, paid, balance, invoiced (Sent / Paid invoices less credit notes; Draft and Cancelled don't
  count) and still to invoice (only when the person can see invoices).
- Notes on the order: `POST /log/sale/{id}` (`LOG_ENTITIES` now has `sale`); the timeline `GET /activity/sale/{id}`.
- Opening it is remembered for Recently viewed (`recent_views` entity `sales`).

## Amend order

**Amend order** (an action on the page; `?amend=1` opens it) changes a converted order's lines, quantities, prices and
terms with a reason, and the **Amendments** tab lists each amendment. See `docs/SALE_AMENDMENTS.md`.

## Where

- Backend: `server.sale_context`, `_timeline_record` (sale), `LOG_ENTITIES`, `RECENT_VIEW_ENTITIES`.
- Screen: `frontend/src/pages/SalesOrderPage.jsx`, route in `App.js`, `lib/apps.js` `EXTRA_ROUTES` (`/sales/` lights Sales).
- Tests: `backend/tests/test_sale_record_page.py`, `frontend/src/pages/SalesOrderPage.test.jsx`.
