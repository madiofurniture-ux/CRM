# Stock & incoming catalogue

A MADIO-branded catalogue of furniture that is **ready in the store** plus furniture **on its way from vendors**,
for customers and architects. Catalogues → **From stock & incoming** (`/catalogues/stock`,
`pages/StockCatalogue.jsx`).

## What goes in

| | Rule |
|---|---|
| **In stock** | A stock item's pieces free to sell: on hand − reserved by confirmed orders (the same figure as the quotation stock check). Items marked Sold or Missing have none, but still show as Arriving under their own code when more are on order. |
| **Arriving** | What is still to come on an **Issued** purchase order: each product line's qty − what has been received. Draft POs (not ordered), Received and Cancelled ones add nothing. Charge lines (transport, packing) are never products. |
| Same product both ways | A PO line whose code is a stock item adds to that item: "2 in stock · 3 more arriving by 15 Dec". An item whose pieces are all reserved but more are coming shows as Arriving. |
| New product on a PO | A line that is not a stock item yet is its own product: name, size and finish read off the line (`po_reader.item_from_line`), the line's pictures from the vendor's document (`po_pictures`), and the price the Receive goods dialog will give it (landing × the division's catalogue markup, rounded up to ₹100). It has no code until it is received. |

Arrival dates are the PO's `expected_date`. A date already passed prints "Arriving soon"; no date prints "On order".

Never returned or printed: the vendor's name or code, a PO line's own code (often the vendor's), the PO number,
the landing price.

## The screen

Filters: division (Furniture first), category, In stock / Arriving / Both, search. Every listed product is ticked
when the list fits in one catalogue (200); a longer list starts empty. The form: title, subtitle, show prices
(before GST), show how many pieces, staff only.

## The PDF

`catalogue_pdf.render` (the Virtual Catalogue's renderer) with an availability label over each picture (green
In stock, amber Arriving by …), the cover's count line ("20 in stock · 4 arriving") and its own "How to order"
steps. Two products a page.

## Saved as a catalogue

`origin: "stock"`, with `entry_keys` (`item:<id>` / `po:<po id>:<line>`), `all_matching`, `filters`,
`show_prices`, `show_quantities`, `stock_count`, `incoming_count`. It is shared by link like any catalogue.

**Make again with today's stock** (Catalogues card menu, `POST /catalogues/{id}/regenerate`) makes the next
version, so shared links open it:
- made from **everything listed** (`all_matching`): it takes everything the saved filters match today, so new
  stock and new orders appear;
- made from **picked products**: it keeps those still in stock or on their way (whatever the list was filtered by
  when they were picked) and drops the rest.

A stock catalogue can't be replaced by an upload ("Publish new version"), and a Virtual Catalogue one can't be
replaced by a stock one.

## API

| Route | |
|---|---|
| `GET /stock-catalogue/items?division=&category=&kinds=stock,incoming&q=` | the candidates, counts and category facets (Stock view) |
| `POST /stock-catalogue` | `{keys | all_matching, filters, title, subtitle, show_prices, show_quantities, audience, note, replaces}` (Stock view + Catalogues create) |
| `POST /catalogues/{id}/regenerate` | the next version with today's stock |

Pure rules: `backend/stock_catalogue.py`. Server block: "Stock & incoming catalogue" in `server.py`. Tests:
`backend/tests/test_stock_catalogue.py`.

Not included: Vendor Orders (`manufacturer_orders`, D&W job work with one amount and no product lines) and vendor
quotation requests not yet awarded.
