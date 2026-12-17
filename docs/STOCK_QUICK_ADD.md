# Quick add: a stock item from the phone

Inventory → **Quick add** (and **Add Item** on a phone, under 640 px wide) opens a short form for adding a piece
while standing in front of it. `frontend/src/components/stock/QuickAddItem.jsx`; no new server route: it saves
through the normal `POST /inventory`.

## What it asks

1. **Photo first**: "Take photo" opens the back camera (`capture="environment"`), "From gallery" picks one. The
   photo is made small on the phone (`shrinkImage`, ≤1800 px) and cleaned up on the server as any new item's
   picture is (docs/STOCK_PICTURES.md).
2. **Name** (the only required field), **division**, **category** (Master Data list `inventory_categories`),
   **MRP before GST**, **quantity** (− / + buttons, number keypad), **kept at** (a floor from Master Data) and
   an optional **model no**.
3. The **code** is shown before saving ("Will be saved as MF-0645") and given by the server on save, in the
   division's series (docs/STOCK_SKU.md).

**Save & add another** keeps division, category and place and clears the rest, so a row of sofas goes in one after
another. Division, category and place are also remembered on that phone (`localStorage` key `madio.quickAdd`).
**More fields** opens the full form with what was typed (vendor, sizes, price breaks, reorder level…).

## What it never asks

- **Landing cost**: only the admin and the promoters may see landing prices, so the short form has no cost box and
  sends no `cost`. Those who may see it add it on the full form.
- **Vendor**: optional on a new item (docs/INVENTORY_REVAMP_PLAN.md step 5); the item shows "Vendor missing" until
  one is set.

## Same name already in stock

When the name matches an item already in stock (case, spaces and punctuation ignored: "3-Seater Sofa" =
"3 seater sofa"), the form lists its code and asks to check it isn't the same piece. It is a hint, not a block:
two pieces may share a name. Virtual catalogue items are left out.

## Salesforce and Dynamics

- **Salesforce**: the mobile app's Quick Actions with a compact layout (a few fields, defaults) and Duplicate Rules
  that warn on a matching record. A photo is attached as a file after the record is saved, full size.
- **Dynamics 365**: Quick Create forms (a short form for a new row) and duplicate detection rules; the Warehouse
  Management app does not create products. Product images are added from a computer.
- Ours puts the photo first, shrinks it on the phone, remembers the last division / category / place, and shows the
  stock code before saving.
