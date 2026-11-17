# Add stock from a vendor document

Inventory → **Add from vendor document** (anyone who may create Stock items).

A vendor's quotation, proforma or invoice (PDF, Excel / CSV or a photo) is read into a preview of stock items, and the
ticked ones are created. **No purchase order is made**: this is for loading what is already in the showroom, or on its
way, so it can be quoted. If the goods are on a purchase order, use Receive goods on that order instead
(`docs/PURCHASE_RECEIPT.md`), otherwise the stock would be counted twice.

## What you see before anything is saved
One row per item in the document, with:
- the vendor's picture for the row (PDF / Excel documents that carry them);
- quantity, rate, GST, and the **landing cost** per unit (people who may see landing prices only): the billed rate grossed up
  by the *billed share*, plus the row's share of any charge lines (transport, packing, loading …);
- a suggested code continuing the company's series (`MF-0643` → `MF-0644`), name, model no, category and **MRP**
  (landing cost × the catalogue markup, rounded up to the next hundred) — all editable;
- an item already in stock with the same model number or name is flagged; the row can go **Add to an existing item**
  (only its quantity goes up) instead of making a duplicate;
- charge lines are not stock: they are ticked off and their value is spread over the items.

"Also add these quantities to stock" puts each quantity on the shelf as a Receipt in the stock ledger
(`source_doc` = the document's number). Untick it to create the items at zero and receive them later.

## Rules
- Everything is checked first; a bad line (code already in stock, two new items with one code, no name) saves nothing.
- Landing cost is worked out on the server from the document's own figures, never taken from the screen.
- Items are built by the same function as Receive goods (`_stock_item_from_po`): vendor, division, HSN, GST, unit,
  pictures cleaned like stock pictures.
- A company's loads take turns (`_STOCK_DOC_LOCKS`); at most 300 rows at a time; the vendor must belong to the company.
- The read step saves nothing except the pictures it finds, which are kept for a day (like the PO reader's).

## Where
`POST /api/inventory/import-document/read` (multipart: `file`, `billing_pct`, optional `vendor_id`, `division`) and
`POST /api/inventory/import-document/apply` in `server.py` ("Add stock from a vendor document");
`frontend/src/components/stock/StockDocumentDialog.jsx`, the button on `pages/Inventory.jsx`.
Tests: `backend/tests/test_stock_document_import.py`, `StockDocumentDialog.test.jsx`.

## Attaching a vendor invoice to an Issued PO
A PO that is already **Issued** can't take an invoice that lifts its total past the sign-off limit (it would be Issued
without approval). The refusal now says what to do: set the PO back to Draft, attach the invoice, have it approved, then
set it to Issued (`docs/PO_INVOICES.md`). A PO typed in with a single ₹0 placeholder line and issued straight away is the
usual way to meet this; read the vendor document in Draft instead.
