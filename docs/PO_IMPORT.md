# Purchase order import (Purchase Orders → Import from book)

Adds the purchase orders in MADIO's **Purchase Order workbook** to a company that already has data. **Nothing is
replaced.** It is not the Go-live Data load, which archives and replaces all business data.

**Code:** `backend/po_import.py` (pure: read the book, decide what to add), the "Purchase order import" block of
`server.py` (`POST /api/purchase-orders/import/preview` and `/apply`, administrators only),
`frontend/src/components/purchasing/PoImportDialog.jsx`, the button on `pages/PurchaseOrders.jsx`.
**Tests:** `backend/tests/test_po_import.py` (a made-up book in the real layout).

## How to use it
1. Purchase Orders → **Import from book** (administrators only).
2. Choose the workbook (.xlsx, up to 15 MB) and tap **Check the book**. Nothing is saved yet. The preview shows how many POs
   are in the book, how many would be added and how many are already here, the value, the dates, new vendors, anything
   needing a look, one line per PO (first 25, "Show all" for the rest), and the number the next PO will get.
3. Tap **Import**. Confirm. The result says what was added.

## What it does and doesn't do
- Reads the sheet called **Purchase Order** with the go-live reader (`go_live_import._purchase_orders`): one PO per PO
  number; rows without a number add lines to the PO above; a repeated number adds lines to the same PO; "Batch: …" rows
  annotate the line above; a blank vendor is taken from an AHF invoice number, else "Vendor not recorded".
- **A PO number the company already has is left alone** (compared ignoring spaces and case). Running the import again
  adds nothing. Nothing in an existing PO is ever changed.
- **Vendors:** a vendor already in Master Data with the same name (ignoring case and punctuation) is reused; otherwise one
  with a similar name, only when exactly one exists (the preview lists these); otherwise a new vendor is made, coded after
  the company's highest `VEN-nnn`. Spellings of one supplier in the book are one vendor.
- **Status and sign-off:** a row with an invoice number or a Receive Date makes the PO **Received**, else **Issued**. A PO
  over ₹1,00,000 carries "approved by Go-live import" so it can still be edited (as the go-live load does).
- **Money:** the book's VALUE becomes the line value (rate × quantity), GST 0, exactly as the go-live load; fix a PO's GST on
  the PO if it should be shown separately.
- **Not touched:** stock (the "MAP STOCK LIST" sheet is ignored), quotations, customers, payments. No goods receipts or
  tasks are made by the import. Opening Goods Receipts later lists **Issued** POs as Expected quietly, as it does for any
  Issued PO from before goods receipts existed (no tasks), so mark the old ones Received if they are not outstanding.
- Records are marked `source: "po import"` and carry the importer's name; the import is on the audit trail.

## Numbering from now on
A company whose POs are numbered like the book (`AF/25-26/174`: prefix / financial year / a running number that carries
on across years) gets new POs in the **same series**: `lifecycle.next_po_no` takes the highest running number, adds one, and
uses the current financial year's label (after `AF/26-27/178` comes `AF/26-27/179`; after 1 April 2027, `AF/27-28/179`). A
split such as `AF/24-25/027/2` counts as 27; numbers that don't fit the pattern are ignored; if several prefixes appear
(a typo in an old book) the one with the highest number wins. A company with no such POs keeps `PO-YYMM-NNN`.

## Entering one order under its own number (administrators)
An order raised outside the CRM keeps its number: on **New Purchase Order**, an administrator sees a **PO number** box
(placeholder: the number the next order will get). Type for example `AF/26-27/213` (spaces around the slashes are tidied);
a number that already exists, however it is typed, is refused (409); anyone else's typed number is ignored and the next
number is used. Nothing can change a PO's number afterwards. `GET /api/purchase-orders/next-number` gives the next one. After
`AF/26-27/213` and `AF/26-27/216` are entered, the next order is `AF/26-27/217`.

## The MAP stock register's "Purchase order" sheet
The same import also reads the MAP stock list workbook, whose *Purchase order* sheet is a running log in its own layout
(`DATE, Q.NO, Purchase No, Stock/Customer, Vendor Details, Product Details, Qty, Used Site, Used QTY, Stock, Stock QTY,
Value, Invoice No, Invoice Date`). It is recognised by its *Used Site* column, and only then:

- a number typed `AF/26/27/187` is read as `AF/26-27/187`; a number typed with last year's label for an order that is in
  the sheet under this year's (`AF/25-26/167` in May 2026) adds its lines to that order;
- an entry with **its own date and no PO number**, or a row naming **another vendor** than the PO above, is not glued onto
  that PO. With no number it can't be a PO either, so it is left out and counted in the preview's notes
  ("entry without a PO number");
- "used at …" rows add nothing (where the goods went is not part of a PO); an order the register shows used on site or in
  stock is **Received**, otherwise Issued;
- a PO with no vendor takes its division from all of its lines, not just the first.

Most rows of the register carry no value, so those POs load at ₹0 (the preview counts them as "no value"). Stock itself,
and the *Map stock* sheet, are not loaded by this import.
