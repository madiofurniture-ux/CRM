# Read vendor document: a vendor's PO / proforma / invoice → a new purchase order

**Code:**
- `backend/po_reader.py`;
- `POST /api/purchase-orders/read` and `GET /api/purchase-orders/read/status` in `server.py` (before the
  purchase-orders CRUD);
- "Read vendor document" in `frontend/src/pages/PurchaseOrders.jsx`.

**Tests:** `backend/tests/test_po_reader.py` (synthetic documents; the Anthropic client is faked).

## What it does

On Purchase Orders, **Read vendor document** takes a vendor's purchase order, proforma invoice, tax invoice or
quotation, either as a PDF or as a photo (JPG / PNG / WebP, up to 15 MB). The new-PO form opens already filled in:

- the vendor;
- the date;
- the item rows (description, HSN, qty, unit, rate, discount %, GST %);
- remarks such as "From Proforma Invoice SW/PI/2026-117 dated 2026-10-14".

A yellow note above the form shows:

- the file it came from;
- the document number and the vendor's GSTIN;
- the document's total beside the form's total, with a warning when they differ;
- anything the reader could not find.

**Nothing is saved until the person presses Create.** The PO then goes through the normal create route: server
numbering, totals and the approval threshold all apply as usual. Reading needs the right to create purchase orders
(the `inventory` module, like every PO route).

## The two readers

1. **A PDF with text** is read on the server with pypdf, and nothing leaves the server. It finds:
   - the document number and date (day first: 03/04/26 is 3 April; "DATE :- 28/09/2026" too);
   - the GSTINs, and the seller's printed name (the first "… Pvt Ltd / Industries / Traders" line that is not under a
     Customer / Bill to heading);
   - item rows, in either layout:
     - on one line ending in "qty … rate … amount", where qty × rate (less a discount) must come to the amount;
     - numbered items laid out "SR · item · model · QTY · size · remark · RATE · AMOUNT", running over up to 8
       lines (a sofa with its seat sizes on separate lines). The item ends at "rate amount"; the qty is the earlier
       number for which qty × rate = amount. Model codes (C017, ES0500/EC279) and sizes (132”X42”, 16") are never
       taken for numbers;
   - HSN only when the document has an HSN / SAC column (otherwise a model number like 2516 would pass for one);
   - GST % on the row, or the document's single CGST + SGST / IGST / GST rate when it matches the tax charged;
   - the totals block: taxable value, CGST / SGST / IGST, grand total. When the PDF prints the amounts apart from
     their labels, an amount on a line of its own is used only if it equals the rows' sum, the tax at the document's
     rate, or their total.
2. **A photo, or a scanned PDF with no item rows**, is read by Claude through the Anthropic API.
   - It uses model `claude-opus-5-5`, with server-side fallback to another model if that one is unavailable.
   - The answer must follow a fixed JSON schema (`DRAFT_SCHEMA`).
   - This reader is **off unless the server has `ANTHROPIC_API_KEY`** (Render → service → Environment; listed in
     `render.yaml` with `sync: false`).
   - When it is on, the document is sent to Anthropic. When it is off, a photo or scan is refused with a message
     saying so, and text PDFs still work.
   - A refusal, a cut-off answer, a bad key, a rate limit and an outage each get their own plain message.

The file's type is read from its first bytes. The browser's content type is not trusted.

A photo is sent as a JPEG of at most 2000 px, turned the right way up. The re-encoding drops the camera's location and
other metadata.

The product pictures beside each row come in with the PO (each line shows a small one). Receive goods then puts
them on the stock item: see docs/PURCHASE_RECEIPT.md.

## Vendor match

The vendor is matched against this company's Vendors only, in this order:

1. The GSTIN on the document, when a vendor record carries the same `gstin`. Our own GSTIN (Business Settings) is
   skipped, because it is the bill-to.
2. Otherwise, the longest vendor name printed in the document, so "Sunrise Woodcraft" wins over "Sunrise".

When neither matches, the vendor is left blank and the note asks the person to pick one.

## Limits

- The first 20 pages of a PDF are read.
- A password-protected PDF is refused.
- A numbered item longer than 8 lines, or a row whose qty × rate doesn't equal its amount (other than by a
  discount on a one-line row), is missed. The total check in the note shows this.
