# Stock sites and transfers

MADIO keeps stock in more than one place: the Kondapur showroom and the Bollaram godown. A **site** is one of those
places. Floors and shelves inside a site stay as they were (`location` and `places`, docs/STOCK_PLACES.md).

## How Salesforce and Dynamics do it
- **Dynamics 365 Supply Chain**: sites and warehouses; stock is held per warehouse; a *transfer order* ships out of one
  warehouse into an in-transit warehouse and is received at the other. This is the model followed here.
- **Salesforce Field Service**: Locations hold Product Items (stock per location); a *Product Transfer* moves stock
  between them and is marked received. It has no in-transit stock of its own.

## Sites
- Settings key `stock_sites` (per company): `[{id, name, kind, address, default}]`, at most 12. With nothing saved a
  company has one site, "Main store" (`stock_sites.default_sites()`).
- `GET /stock-sites` (inventory view), `PUT /stock-sites` (admin). Names are unique (case ignored); an id stays when a
  site is renamed. Exactly one site is the **main** site.
- Refused: removing a site that holds stock or is on an open transfer; changing the main site while any item has stock
  recorded at another site or on the way.
- Screen: Stock → Stock Transfers → Edit sites.

## Stock per site on an item
- `inventory.qty` stays the company's stock of record. `site_stock` = `[{site_id, qty}]` holds the pieces at the
  other sites, `in_transit` the pieces on the way. The **main site holds the rest**:
  `qty − sum(site_stock) − in_transit` (`stock_sites.by_site`).
- So every sale, invoice, receipt and adjustment that names no site keeps working unchanged: it acts on the main site.
- When `qty` falls (a sale issued, an adjustment) and the main site can't cover it, the other sites are trimmed
  (`stock_sites.trim_site_stock`, called from `_bump_item_qty` and the item form).
- The item form may send `site_stock` (checked, never more than `qty − in_transit`); `in_transit` is server-owned.
- The item page (`/inventory/:id`) shows "Stock by site" when the company has two or more sites
  (`GET /inventory/{id}/context` → `by_site`, `in_transit`).

## Transfers
- Collection `stock_transfers` (tenant-scoped), number `TR/26-27/0001` per financial year (`_claim_series_no`).
- `POST /stock-transfers` (inventory create; `request_id` saves once): `from_site`, `to_site`, `lines`
  `[{inventory_id or sku, qty}]`, `note`. Starts as **Draft**; nothing moves.
- `PUT /stock-transfers/{id}` (inventory edit): a Draft only.
- `POST /stock-transfers/{id}/stage` (inventory edit):
  - Draft → **Dispatched**: refused if the source site has too few. Pieces leave the source and become `in_transit`.
    Stock Ledger: a Transfer out of the source and a Receipt into "In transit".
  - Dispatched → **Received**: pieces go from `in_transit` to the destination site. Ledger: a Transfer out of
    "In transit" and a Receipt into the destination.
  - Draft → **Cancelled**.
  - Each pair nets to zero, so `qty` never changes. Ledger lines carry `stock_transfer_id` and `source_doc`.
  - Who and when: `dispatched_by/_at`, `received_by/_at`, `cancelled_by/_at`.
- Writes take turns per company (`_STOCK_TRANSFER_LOCKS` and `_STOCK_MOVE_LOCKS`); an item that changed meanwhile
  answers 409.
- Screen: `/stock-transfers` (`pages/StockTransfers.jsx`), Stock app, inventory grant.

## Orders and goods received
Step 2b of docs/INVENTORY_REVAMP_PLAN.md. Nothing here shows for a company with one site.

**How Salesforce and Dynamics do it.** Dynamics 365 puts a site / warehouse on the sales order and on the purchase order
(header, copied to each line); the order ships from it and the purchase is received into it. Salesforce Field Service
draws consumed products from a Product Item at a Location and receives Product Transfers / shipments at a Location; a
plain Salesforce Order has no warehouse at all. We follow Dynamics, at the order header only: one order, one site.

- **Sales order**: `sales.site_id` (blank = the main site; a removed site also falls back to the main one). Picked on the
  order page's **Stock from** card (`components/stock/StockSiteCard.jsx`, `PUT /sales/{id}/site`, Sales edit; logged
  on the order's activity). `GET /sales/{id}/context` returns `stock_site` {site_id, name, sites, short}: `short` lists
  the pieces still held for the order that the site doesn't have (`stock_sites.order_shortfall`), so they can be moved
  across with a transfer first. A form save of the order never clears the site.
- **Invoice**: its Issue moves take the pieces out of the invoice's own `site_id`, else its order's, else the main site
  (`_invoice_site`); the ledger line carries `site_id` and the site's name as `warehouse`. A cancelled invoice and a
  credit note put the pieces back at the site they left (`_credit_stock`), and cancelling a credit note takes them out
  there again.
- **Goods received**: Receive goods has a **Receive at** picker (`receive-plan` returns `sites` and the `site_id` it
  starts on: the PO's last site, else the main one). `POST /purchase-orders/{id}/receive` takes `site_id`; the Receipt
  lands at that site and the PO remembers it as `receive_site_id`, so the next receipt goes there unless changed. An
  unknown site answers 400.
- **Pieces held for orders stay one company-wide hold.** Reservations don't move between sites; only real movements do
  (`_post_stock_move` moves the site split for any line that names a `site_id`: out of that site first, the rest off
  the main site; in to it after the total rises, `_move_site_stock`).

## On the stock list
With two or more sites the Stock list (`pages/Inventory.jsx`) shows a **Site** filter and a **By site** column
("Kondapur 6 · Bollaram 4 · 1 on the way", `lib/stockSites.js`, the same sum as `stock_sites.by_site`). Picking a
site lists only items that have stock there; the Qty reads "4 of 10" and the MRP and Cost totals count that site's
pieces. The list draws 120 items at a time with Show more, and on a phone the filters fold behind one Filters button.
The Stock Ledger's own Transfer moves stock between floors of one site; moves between sites go through Stock Transfers.

**How Salesforce and Dynamics do it.** Dynamics 365's on-hand list filters by site and warehouse and shows a row per
warehouse; Salesforce Field Service lists Product Items per Location. We keep one row per item with the split beside it.

## Not yet
- Low stock and stock counts per site.
