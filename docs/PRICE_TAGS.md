# Price tags, and what loading stock carries for them

## The tag
Stock → Inventory → **Print price tags (N)** prints the items listed on screen (use the search and filters to choose;
up to 300 at a time) on A4, **six tags to a page, three across and two down**, in the showroom's own layout:

| On the tag | From the stock item |
|---|---|
| Picture | the item's main picture |
| Product Code | our own stock code (`sku`), the one Store Walk, the quotation picker and Stock show, so a tag can be typed straight into a search |
| Model No | `model_no` (the vendor's code), on its own line, only when it has one that differs from the stock code |
| Product Type | `name` |
| Material | `material_finish` |
| DIMENSIONS | `dimensions` as typed ("L-8.9*W-3.2*H-1.7", "141 x 52 x 77 cm"); else the measured width × depth × height |
| PRICE | `mrp`, Indian grouping, "4,80,000/-" |

A line with nothing to print is left out. The landing price is never on a tag. Anyone who may view Stock can print.
The single small label with a barcode (the tag icon on an item) is unchanged.

`dimensions` is a new free-text field on a stock item (Inventory form: "Dimensions on the price tag"), because a sofa set
or a recliner is not three numbers. The measured `*_mm` fields stay as they were.

## Loading with the tag details and a multiplier
Both ways of loading stock from a vendor's document — **Receive goods** on a purchase order and **Add from vendor
document** on Inventory — now show, for every new item:
- **Material** and **Dimensions** for the tag, pre-filled with what was read from the line and editable;
- an **MRP** worked out as **landing price × a multiplier typed at the top of the dialog** (it starts at the company's
  catalogue markup, MADIO 2.6), rounded up to the next hundred. Changing the multiplier re-prices every new item; an MRP
  typed on an item is kept ("MRP (typed)").

The server works the price out itself from the landing price (`_mrp_from_landing`, `mrp_auto` + `markup` on the request),
so the figure is right even for someone who may not see landing prices. The multiplier must be between 1 and 20.
Landing price is as before: the billed rate grossed up by the billed share, plus its share of charges and extra costs
(`docs/PURCHASE_RECEIPT.md`).

## QR code: scan a tag to quote it
Every tag with a stock code prints a QR code beside its price. It holds the app's own address for that code,
`https://crm.madio.in/scan/<code>` (the address of whichever site printed the sheet: Inventory sends
`window.location.origin` as `link_base`; the server keeps it only if it is a bare `http(s)://host[:port]`, else the QR
holds just the code, `price_tags.qr_text`).

- **Any phone camera** (iPhone included): the link opens `/scan/<code>`, which goes to Store Walk with `?add=<code>`;
  the product is added to the walk's basket (or, if several match, the search shows them). Signing in first if needed.
- **Store Walk's own scanner** (phones whose browser can read codes, e.g. Chrome on Android) reads the same QR, or a
  plain barcode holding the code (`codeFromScan` in `pages/StoreWalk.jsx`).

Tags printed before this have no QR; reprint them from Inventory to get one.

## Where
`backend/price_tags.py` (rendering, pure), `POST /api/inventory/price-tags.pdf`, `_stock_item_from_po`,
`/purchase-orders/{id}/receive` and `/inventory/import-document/apply` in `server.py`;
`components/purchasing/ReceiveGoodsDialog.jsx`, `components/stock/StockDocumentDialog.jsx`, `pages/Inventory.jsx`.
Tests: `backend/tests/test_price_tags.py`, `test_stock_reorder_and_qr.py`, `StockDocumentDialog.test.jsx`,
`pages/StoreWalk.scan.test.js`.

## Where a scan opens
A tag's QR code holds `<app>/scan/<code>` (any phone camera opens it); `pages/ScanTag.jsx` decides where it lands
(`lib/scanTarget.js` `scanTarget`):
- Quotations access only (sales): Store Walk with the product added, as before.
- Stock access only (store staff): the stock item's own page, `/inventory/:id` (stock, places, pictures, history). The
  item is found by `GET /inventory/by-code?code=` (exact code, any case, this company only; stock view grant; 404 when no
  stock item has it, e.g. a vendor-catalogue MV code).
- Both: a choice of "Open the stock item" or "Add to a quotation", with "Always do this on this phone" (kept in the
  browser, `madio.scanTarget`). A code that isn't a stock item goes to Store Walk.

Inventory also has a **Scan** button (`components/stock/CodeScanner.jsx`) on phones whose browser can read codes from
the camera (Chrome on Android; iPhone Safari can't, so there the phone's own camera app reads the tag and opens the
link). It opens the scanned item straight away.

