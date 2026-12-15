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
   Catalog. Reports can disagree on what is sellable.
5. **Code uniqueness is checked in code only.** The `(tenant_id, sku)` index is not unique, so two saves at the same
   moment with the same typed code could both land. *Fixed by step 4.*
6. **Vendor code is required on every new item**, which blocks a quick add when the supplier is not known yet. *Fixed by step 5.*
7. **No variants.** A sofa in three fabrics or a MAP texture in six shades is either one item or many unrelated ones.

## Plan, in order
| # | Step | Salesforce / Dynamics | Size |
|---|---|---|---|
| 1 | **Automatic SKUs per division + Division on the form** (this PR, docs/STOCK_SKU.md) | SF Auto Number; D365 number sequence | Done in PR |
| 2 | **Sites**: Kondapur showroom and Bollaram godown as real sites with stock per site, transfers as a record (out of one, into the other, in transit), counts and low-stock per site | D365 sites + warehouses + transfer orders (best fit); SF Field Service Locations + Product Items + Product Transfers | Large |
| 3 | **One status list** and a one-time clean-up of item statuses; Sold / Reserved worked out from orders only | D365 inventory status + reservations; SF has no stock status natively | Small |
| 4 | **Unique code index** after a duplicate check (any found listed for a decision first, nothing renamed silently; see "Unique stock codes" below) | Both enforce unique product numbers | Done in PR |
| 5 | **Quick add**: vendor optional on a new item, flagged "Vendor missing" until set (Inventory chip + row label; `InventoryCreate` no longer requires `vendor_code`; a vendor that is set can be changed, not removed, `_refuse_vendor_removal`) | D365 allows released products without a vendor | Done in PR |
| 6 | **Variants** (fabric / finish / shade) under one product, each with its own code (`MF-0644-01`) and stock | D365 product masters + dimensions (best fit); SF has none natively | Large |
| 7 | **Scan to count and receive** with the QR already on price tags | D365 Warehouse Management mobile app; SF Field Service mobile | Medium |
| 8 | **MV codes for products added by hand to a quotation**, which also become the line's model number; partner products print their MV code (docs/QUOTATIONS.md "Products added by hand get an MV code") | SF needs a Product on every line (placeholder product); D365 write-in products have no number | Done in PR |
| 9 | **Pictures from the phone camera**: "Take photo" on the item's pictures and on the new-item form opens the back camera; every picture is made small on the phone (≤1600 px JPEG) before it uploads, then cleaned up on the server as before (docs/STOCK_PICTURES.md "Taking pictures with the phone camera") | SF mobile app attaches a camera photo to a record as a file, full size; D365 product images are added from a file on a computer, and the Warehouse app takes no product pictures. Neither shrinks the photo, so ours is lighter on mobile data and on the 512 MB database | Done in PR |

Each step lands as its own pull request with tests; merging to the live CRM waits on Jags' yes.

## Unique stock codes (step 4)
- `("inventory", "sku", "A stock code is used once")` is one of `server.INTEGRITY_INDEXES`: a unique index on
  (tenant_id, sku) for non-blank codes. Like the other rules it is built at start-up only when no two items of any
  company already share a code. Until then **Admin → Data check → uniqueness rules** lists each shared code with
  links to the items; the admin changes a code (or removes the extra item) and presses Check again. Nothing is renamed
  automatically.
- A save that would reuse a code gets 409 "Stock code MF-0010 is already used by Sofa A." (`_raise_duplicate`).
- Putting back archived stock after a go-live load gives a second archived item on one code the next free code, as it
  already did for a code taken by a different product today.
- Salesforce enforces a unique Product Code only through a duplicate rule or validation; Dynamics 365 makes the item
  number the product's key, so it can't repeat. Both refuse a repeat, which is what this does.

