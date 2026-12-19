# Stock colour and finish

Asked for by jags on 2026-12-19 ("Filters colors, finish") with the stock sweep.

## What an item carries

- `colour` and `finish` (free text, at most 60 characters each) on every stock item, next to `material_finish`
  (the "Material" line printed on the price tag). The Stock form and phone Quick add offer the company's own words as
  you type (what its stock already uses, then the common names), so "Grey" isn't typed five ways.
- Receive goods, Add from vendor document and an order-sheet PO line carry them onto a new item: what is typed on the
  screen first, else the PO line's `colour` / `finish` (MAP order sheets have both columns).

## Filters

- Inventory has two more filters, **Colour** and **Finish**, with how many items each value holds and "No colour" /
  "No finish" to find what still needs one. They follow the division filter, like Category, and are remembered.
- An older item with no colour or finish of its own is filtered by the first colour / finish word in its material,
  then its name ("Walnut veneer, matte" reads as Walnut, Matte; "Off White fabric sofa" as Off White). The words live
  in `frontend/src/lib/stockLooks.js`. Setting the item's own colour or finish replaces the guess.
- The search box finds colour and finish too, and so does the product picker on quotations (`GET /inventory/lookup`
  searches `colour` and `finish`; its colour filter and facets use the item's own colour first).

## How the big CRMs do it

- **Salesforce**: colour and finish are custom picklist fields on Product, filtered in list views; variants (one
  product in several colours) need CPQ / Commerce.
- **Dynamics 365**: product *variants* over colour / size / style dimensions, with a product family's attributes
  filtered in the product list.
- We keep one stock item per piece (as now) with colour and finish as plain fields, filtered on the list. Variants
  can come later if the same model is stocked in several colours under one code.
