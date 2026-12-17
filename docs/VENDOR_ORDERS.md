# Vendor Orders

Stock → **Vendor Orders** (`/manufacturer-orders`, record page `/manufacturer-orders/:id`). Orders placed with a
manufacturer for a site (MADIO D&W's "MDW Tracking" sheet: AlDoor, NHPC …). Collection `manufacturer_orders`,
workflow entity `vendor_order`.

## What an order holds (the sheet's columns)

| Sheet | Field |
| --- | --- |
| Order ID | `import_ref` (the CRM gives its own `order_code`, `MO-YYMM-NNN`) |
| Date | `order_date` |
| Group | the vendor (`vendor_id`) |
| Site / Client | `site_name` / `client_name` |
| Description, picture | `description`, `image_url` |
| Actual | `subtotal` (before GST) |
| Add 9% / Final | half billing, below |
| Status | `status` |
| Quote no | `quote_id` (linked when the quote is found) |
| Cash due / BT due / Paid / % settled / Settlement | worked out on the server |

Several vendors asked to quote first? Use **Procurement** ([VENDOR_RFQ.md](VENDOR_RFQ.md)): only the chosen quote
becomes a vendor order here, carrying `rfq_id`.

Stages: Quoted → Confirmed → In Production → Ready → Dispatched → Delivered → Installed, and Cancelled (closed,
lost). Saved workflows gain Ready and Cancelled on read (`tenancy.with_locked_stages`).

## Half billing

`billing_pct` (default for the sheet: 50). GST is charged on the billed share only, as the sheet's "Add 9%" (18 % on
half):

- BT part (bank transfer) = actual × pct + GST on it
- Cash part = actual × (100 − pct)
- Final total = BT part + cash part

An order with no `billing_pct` keeps the older typed split (`bank_amount` / `other_amount`). The cash leg and the
half-billing figures are hidden in privacy mode (`MANUFACTURER_ORDER_MASKED_FIELDS`,
`MANUFACTURER_ORDER_HALF_BILLED_MASKED`).

## Payments and settlement

- Record payment on one order: `POST /manufacturer-orders/{id}/payments` (mode BANK_TRANSFER or OTHER = cash).
- **Pay vendor**: `POST /manufacturer-orders/vendor-payment` spreads one payment over the vendor's open orders,
  oldest first (date, then order code), as the sheet's FIFO does. Quoted and Cancelled orders are skipped; a
  payment bigger than what is due that way is refused. `preview: true` returns the split without saving. Each
  order's entry carries the same `batch_id`. A wallet can be debited (never a Tally-linked one).
- Settlement (`models.manufacturer_settlement`): Unbilled (no amount yet), Unpaid, Partially Settled, Fully
  Settled, with `pct_settled`.
- Cancelled orders are left out of P&L and the balance owed; Installed orders now count (they were missed before).

## Loading the tracking sheet

Admin → Vendor Orders → **Load tracking sheet** (`backend/vendor_order_import.py`,
`POST /manufacturer-orders/import/preview|apply`). Reads the workbook's **Orders** tab (heading row with "Order ID"
and "Actual"), shows each row and what would happen, then Load adds them:

- an Order ID loaded before (`import_ref`) is skipped, so loading the same book again adds only new rows;
- vendors are matched by name or code, else made (`vendor_type` Manufacturer, division D&W);
- quotes are matched by number (`quote_no` / `display_no`) and POs by `po_no`; customer and project follow the quote
  (`relations.link`);
- pictures in the rows are kept (≤600 px through `_prepare_picture`);
- a row with no date gets today's date and is flagged in the preview;
- the sheet's Payments tab is **not** loaded: record vendor payments with Pay vendor.

## Who sees it

Role module `vendor-orders` ("Vendor Orders"). A Role with no row for it uses its Stock (`inventory`) row
(`permissions.MODULE_FALLBACK`, mirrored in `lib/access.js`), so nobody lost access. The company switch is the
`manufacturer-orders` page (`AuthContext` `TENANT_TOGGLE_OF`).

Admin → Vendor Orders → **Access** (`GET|POST /admin/role-access/vendor-orders[/apply]`, `role_access.open_vendor_orders`):
turns it on for Accounts / Accountant / Finance Executive and Roles limited to D&W (view, add, edit; everyone's
orders) and for Manager / Sales Manager / Management (view). Only widens, never delete. Shows the change first.

## Screen

- List (`pages/ManufacturerOrders.jsx`): views Recently viewed / Open / To pay / Late / All (`ListViewPicker`),
  summary (billed, paid, outstanding, % settled; by vendor, status and settlement), search, division and column
  filters, table with the sheet's columns, or a board by stage (drag to move).
- Record page (`pages/VendorOrderPage.jsx`, `GET /manufacturer-orders/{id}/context`): highlights, stage Path, tabs
  Money / Activity (`ActivityTimeline` entity `vendor_order`) / Details / History; side cards Vendor (Pay vendor),
  Project, Customer, Quotation, Sales order, PO (each only with that module's view grant), the vendor's other open
  orders, Files.
- Dialogs: `components/vendorOrders/` (form, payments, sheet import, access).

Tests: `backend/tests/test_vendor_orders_tracking.py`.

## All buying in one list (Dec 17 2026)

Purchase Orders has a switch: "Purchase orders" (as before) or "All buying", which lists purchase orders, vendor
orders and vendor quote requests together, newest first, with one search box and a type filter. Each record keeps
its own page and its own numbers; nothing was moved or merged in the database. A vendor order's total shows only to
people with "view_cash" with the privacy switch off, because it can hold the cash part. Purchase orders show their
bill value only.

Salesforce does this with related lists and a list view across objects; the Dynamics procurement workspace shows
purchase requisitions, RFQs and purchase orders side by side. We borrowed the one-workspace view, not a merge.
