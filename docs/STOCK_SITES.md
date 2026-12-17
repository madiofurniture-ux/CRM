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

## Not yet (step 2b of docs/INVENTORY_REVAMP_PLAN.md)
- Orders taking stock from a chosen site; goods received into a chosen site; low stock and counts per site.
