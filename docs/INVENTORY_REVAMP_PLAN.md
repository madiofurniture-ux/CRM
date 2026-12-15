# Inventory revamp plan (2026-12-14)

Asked by Jags: "Inventory management needs complete revamp. SKU is not automatically generated and to be manually
added and that needs fixing." Each step is compared with Salesforce and Dynamics 365 (his standing rule). No paid
services.

## What is broken or missing today
1. **Codes typed by hand.** Add Item required a SKU. Divisions already had an SKU prefix (MF / MAP / DW) in Business
   Settings, but nothing used it; Receive goods continued the company's busiest series, so MAP and D&W items got
   MF codes. *Fixed by step 1.*
2. **No division on items added by hand.** The Add Item form had no Division field, so those items fell out of the
   division filter, division price tags and division catalogues. *Fixed by step 1.*
3. **Places are not sites.** Kondapur showroom and Bollaram godown are free-text locations; `places` splits one
   quantity but there is no per-site stock, no transfer between sites with its own record, and the ledger's
   `warehouse` is a separate free-text field ("Main").
4. **Two status lists.** The stock form uses In Stock / Display / Sold / Missing / Reserved
   (`server.INVENTORY_STATUSES`); `lifecycle.INVENTORY_STATUSES` says Available / Sold / Damaged / Blocked / Dealer
   Catalog. Reports can disagree on what is sellable. *Fixed by step 3.*
5. **Code uniqueness is checked in code only.** The `(tenant_id, sku)` index is not unique, so two saves at the same
   moment with the same typed code could both land.
6. **Vendor code is required on every new item**, which blocks a quick add when the supplier is not known yet.
7. **No variants.** A sofa in three fabrics or a MAP texture in six shades is either one item or many unrelated ones.

## Plan, in order
| # | Step | Salesforce / Dynamics | Size |
|---|---|---|---|
| 1 | **Automatic SKUs per division + Division on the form** (this PR, docs/STOCK_SKU.md) | SF Auto Number; D365 number sequence | Done in PR |
| 2 | **Sites**: Kondapur showroom and Bollaram godown as real sites with stock per site, transfers as a record (out of one, into the other, in transit), counts and low-stock per site | D365 sites + warehouses + transfer orders (best fit); SF Field Service Locations + Product Items + Product Transfers | Large |
| 3 | **One status list** and a one-time clean-up of item statuses; Sold / Reserved worked out from orders only (see "One status list" below) | D365 inventory status + reservations; SF has no stock status natively | Done in PR |
| 4 | **Unique code index** after a duplicate check (any found listed for a decision first, nothing renamed silently) | Both enforce unique product numbers | Small |
| 5 | **Quick add**: vendor optional on a new item, flagged "vendor missing" until set | D365 allows released products without a vendor | Small |
| 6 | **Variants** (fabric / finish / shade) under one product, each with its own code (`MF-0644-01`) and stock | D365 product masters + dimensions (best fit); SF has none natively | Large |
| 7 | **Scan to count and receive** with the QR already on price tags | D365 Warehouse Management mobile app; SF Field Service mobile | Medium |
| 8 | **MV codes for products added by hand to a quotation**, which also become the line's model number; partner products print their MV code (docs/QUOTATIONS.md "Products added by hand get an MV code") | SF needs a Product on every line (placeholder product); D365 write-in products have no number | Done in PR |

Each step lands as its own pull request with tests; merging to the live CRM waits on Jags' yes.

## One status list (step 3)
- `lifecycle.INVENTORY_STATUSES` = In Stock / Display / Sold / Missing / Reserved is the only list. The save check
  (`server.INVENTORY_STATUSES`), the Inventory form and filter (`Inventory.jsx` `STATUSES`) and the reports read it.
  `lifecycle.SELLABLE_STATUSES` = In Stock / Display (free to sell). Sold still also comes from orders that hold every
  piece (`_sync_sold_by_orders`, docs/STOCK_FLOW.md).
- The dead-stock alert (`lifecycle.build_alerts`) now reads items as they are stored: a sellable status, pieces on the
  shelf, and 90+ days since `date_added` or else `created_at`; value = MRP × pieces. Before, it only looked for
  "Available" / `date_added`, which saved items never carry, so it never fired.
- Older words on stored items: Inventory → **Fix statuses** (admin, shown when any item carries one; the count comes from `GET /inventory/statuses/review` over every item, not only the rows the list loaded).
  `GET /inventory/statuses/review` groups the words off the list (blank included) with counts and a suggestion
  (`lifecycle.suggest_stock_status`: Available → In Stock, Showroom → Display, Lost → Missing …; Damaged / Blocked get
  none, the admin picks). `POST /inventory/statuses/apply` sets only the status; each run is kept in
  `stock_status_runs` (old word per item) and `POST /inventory/statuses/undo/{run_id}` puts it back, leaving any item
  whose status changed since. Salesforce has no stock status of its own; Dynamics 365 keeps one inventory status list
  per company and works out reserved stock from orders, which is the model followed here.
