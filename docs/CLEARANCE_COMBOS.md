# Stock clearance combos

Ready-made sets from furniture already in the store, priced to move older stock on a thinner margin, that keep
themselves up to date. Screen: **Catalogues → Clearance combos** (`/catalogues/clearance`). Rules:
`backend/clearance_combos.py`. Endpoints: the "Stock clearance combos" block of `backend/server.py`.

## What a combo is

| Kind | Pieces |
|---|---|
| Dining set | a dining table + its chairs (seats read from "6 seater", default 6) |
| Bed with mattress | a bed + a mattress of the same size (king, queen, double, single) |
| Sofa with coffee table | a sofa + a coffee table |
| Bedroom set | a bed + a mattress of the same size + 2 side tables |

Pieces are Furniture inventory items that are free to sell (on hand − held by orders), In Stock or Display, with an MRP
and a landing price. Categories come from `stock_categories.suggest`. An item that is already a whole set ("dining set",
"table with 6 chairs") is left out. Each anchor (table, bed, sofa) is paired with up to two partners that fit best: same
model words, same size, same store. The oldest piece decides the combo's age, and the list shows oldest first.

## Price

1. Landing cost of the pieces × quantities.
2. Price at the target margin: `cost / (1 − target − commission% − delivery%)`, never above the list total.
3. Rounded down to …999 under the band it falls in. If it is at most 8% above a band and `band − 1` still keeps the
   lowest margin, it is pulled under that band (`stretched`).
4. Never below the lowest allowed margin. A combo above the top band, or saving less than the smallest saving worth
   offering, is not made.

Defaults (admin can change them in **Margins & bands**): target 18%, lowest 10%, commission 0%, delivery 0%, saving at
least 5%, any stock age, bands ₹1 lakh / ₹1.5 lakh / ₹2 lakh, all four kinds, rebuild on its own.

## Keeping itself current

* The list rebuilds when the page opens and it is more than 30 minutes old, every 3 hours in the background
  (`_maybe_run_clearance_rebuilds`, per company with combos), and when the settings change.
* A combo is matched to its saved row by its pieces (`key`). Price changes go to `price_history`.
* A saved combo no longer made goes **Sold out** when its pieces are no longer free, else **Dropped**. Nothing is deleted.
* **Hidden** stays hidden and a price typed by hand stays until cleared.
* When a rebuild changes anything, the offer catalogue (`origin: "clearance"`) is made again; links shared from the
  Catalogues page follow its newest version.

## Who sees what

* Anyone with the stock or quotations screen sees combos, selling prices, offer sheets and WhatsApp text, and can make a
  draft quotation.
* Landing cost and margin are worked out on each read for landing-price holders only (`_can_see_cost_prices`: admin and
  the named permission set) and are never stored on the combo, printed or put in WhatsApp text.
* Rebuild now, Price, Hide and the settings need a landing-price holder; saving settings needs the admin.

## Sharing

The offer sheet (one combo) and the offer catalogue print pictures, pieces, offer price before GST, list price and the
saving. Nothing is shared, sent or published on its own: staff share from the Catalogues page or by WhatsApp. Nothing
goes on madio.in.

## Quotation

**Make quotation** makes a DRAFT Furniture quotation: one line per piece at MRP with a discount so the total is the offer
price, `clearance_combo_id` / `clearance_code` on the quote, repeat-safe by `client_request_id`. Discount sign-off rules
of the quotation still apply.

## How Salesforce and Dynamics do it

* Dynamics 365 Sales: product **bundles** (a parent product with fixed child products) priced from a price list, with
  discount lists for promotions. Bundles are made by hand and do not follow stock.
* Salesforce Revenue Cloud / Commerce: **bundles** in the product catalogue plus **promotions** (buy X with Y at a price),
  with a margin guard on the quote in CPQ. Stock-driven bundles need Field Service or a custom flow.
* MADIO's combos are made from stock itself and rebuilt as it sells, with the margin floor and price bands built in,
  which neither does out of the box. What we borrowed: Salesforce's margin guard (lowest allowed margin, flagged red) and
  Dynamics' fixed child quantities per bundle.
