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

- **First page: the company and the stock, then the pictures** (Jags, 2026-12-17: "It should start with
  introduction to Madio and the stock and then pictures of the products"). The first page carries the logo, title and
  count line, then "About <company>" (a few paragraphs) and an "In this catalogue" box (`stock_catalogue.summary`:
  products ready now at our store, products on the way and the first arrival date, the kinds of products, prices before
  GST; counts of products, never pieces, a vendor, a PO or a cost); no product picture is on it, and the products start
  on page 2. The screen fills the About box with the company's own introduction for the division
  (`catalogue_pdf.default_intro`, returned as `intro` by `GET /stock-catalogue/items`); staff edit it, and an empty box
  leaves the About part out (the "In this catalogue" box stays). Saved on the catalogue (`intro`) and kept when it is
  made again. `render(intro=, summary=)`: with either, the first page has no pictures; with neither (the one-combo
  offer sheet) the cover still shows the first pictures. Virtual Catalogue and clearance catalogues pass an intro, so
  they open the same way. Salesforce (CPQ quote templates) and Dynamics 365 (Word templates) both build a printed
  catalogue as a cover / introduction section before the product section.
- **Watermark**: the division logo, faint (`WATERMARK_OPACITY`), over the middle of every product picture, cover tile
  and thumbnail (`render(watermark=True)`; the company's name when it has no logo).

## PowerPoint

Every catalogue made here (and every Virtual Catalogue one) is also made as a PowerPoint deck at the same time
(`backend/catalogue_pptx.py`, 16:9): the same first slide (About and In this catalogue, no pictures), one product a slide (pictures watermarked, the
In stock / Arriving label, code, name, size, material, price before GST) and How to order. It is stored beside the PDF
(`pptx_url`, `pptx_size`) and downloaded with `GET /catalogues/{id}/pptx` (Download PowerPoint on the "ready" dialog and
the Catalogues card menu; the PDF downloads beside it). A catalogue made before this has no deck until it is made
again. A deck that fails never stops the PDF. Shared links still open the PDF.

## Saved as a catalogue

`origin: "stock"`, with `entry_keys` (`item:<id>` / `po:<po id>:<line>`), `all_matching`, `filters`,
`show_prices`, `show_quantities`, `stock_count`, `incoming_count`, `intro`. It is shared by link like any catalogue.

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
| `POST /stock-catalogue` | `{keys | all_matching, filters, title, subtitle, show_prices, show_quantities, audience, note, intro, replaces}` (Stock view + Catalogues create) |
| `POST /catalogues/{id}/regenerate` | the next version with today's stock |

Pure rules: `backend/stock_catalogue.py`. Server block: "Stock & incoming catalogue" in `server.py`. Tests:
`backend/tests/test_stock_catalogue.py`.

Not included: Vendor Orders (`manufacturer_orders`, D&W job work with one amount and no product lines) and vendor
quotation requests not yet awarded.
