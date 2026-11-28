# Read vendor document: a vendor's PO / proforma / invoice → a new purchase order

**Code:**
- `backend/po_reader.py`;
- `POST /api/purchase-orders/read` and `GET /api/purchase-orders/read/status` in `server.py` (before the
  purchase-orders CRUD);
- "Read vendor document" in `frontend/src/pages/PurchaseOrders.jsx`.

**Tests:** `backend/tests/test_po_reader.py` (synthetic documents; the Anthropic client is faked).

## What it does

On Purchase Orders, **Read vendor document** takes a vendor's purchase order, proforma invoice, tax invoice or
quotation as a PDF, an Excel sheet (.xlsx, .xls) or .csv, or a photo (JPG / PNG / WebP), up to 15 MB. The new-PO
form opens already filled in:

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

### Tally invoices (tax invoice + e-way bill)

Tally prints a row's numbers so close together that plain text extraction runs them into one
("11,500.001,754.24185,750.00294018000"). When the plain text gives no item rows, the PDF is read again with its
columns laid out as printed (pypdf layout mode). Then:
- the "No. of Packs" column after the serial number is left out;
- the HSN is the code just before the qty; an earlier 8-digit number is the item's own code and stays in the
  description;
- the invoice number and date printed under their headings ("Invoice No. | e-Way Bill No. | Dated" over a row of
  values) are read from below; the e-way bill number is never the document number;
- "Sub Total ( Tax Inclusive )" takes the rates back to before GST (see Excel below); IGST is read as the tax;
- e-invoice / e-way bill QR codes are not product pictures (square, nearly all black and white).

## Excel and CSV

A spreadsheet is read on the server; nothing leaves it. The busiest sheet of the workbook is used.

- **With a row of headings** in the top 40 rows (one naming a qty column, a rate or amount column, and the item:
  Description / Item / Particulars / Category / Model…), items are read column by column:
  - description = the item, model, size and remark columns, in their order;
  - qty, rate, amount, discount %, GST %, HSN and unit from their own columns. A missing rate is amount ÷ qty; a
    missing amount is qty × rate; an amount below qty × rate is a discount (up to 60%);
  - a row with text but no qty under an item (more sizes, a colour) is added to that item;
  - a heading on two rows ("SR" / "NO.") reads as one; the items end at the first "Total / Taxable / GST" row.
- **Without headings**, the sheet's rows are read as text exactly like a PDF (numbered items over several rows,
  qty × rate = amount).
- Document number, date (a real Excel date too), GSTIN, the seller's name and the totals come from the cells as text,
  as for a PDF; "GST 18%  8,280" in one row counts as the tax.
- A GST column formatted as a percent (Excel stores 18% as 0.18) reads as 18.
- A letterhead in one merged cell (name, address, GSTIN on separate lines) gives the seller's name from its start;
  a "FOR <company>" line beside the bank details counts too. Bank / IFSC lines never do.
- **Rates that include GST.** When the document says so ("Sub Total (Tax Inclusive)", "inclusive of GST",
  "incl. GST"), or its total equals the subtotal and its GST is that total's 18/118 share, each rate and amount is
  taken back to before GST (5,750 → 4,872.88 at 18%) and a note says so. The PO then adds GST once and comes to the
  vendor's total, give or take a few paise of rounding. A plain "Total" row is used as the grand total when it
  agrees with the rest. (Applies to PDFs too: the same text reader.)
- **Pictures** placed on an .xlsx (in an Image column or beside the items) go to the item whose rows they sit on; a
  picture above the first item (a letterhead logo) goes to none. .xls and .csv carry no pictures.
- If nothing can be read and Claude is set up (ANTHROPIC_API_KEY), the sheet's cells are sent to it as text;
  otherwise the person is told to check the headings.
- Old .xls files are read with xlrd. Uploaded spreadsheets are opened with defusedxml protection, a 2000-row /
  60-column limit and a 150 MB unpacked-size limit.

## Vendor match

The vendor is matched against this company's Vendors only, in this order:

1. The GSTIN on the document, when a vendor record carries the same `gstin`. Our own GSTIN (Business Settings) is
   skipped, because it is the bill-to. A vendor's GSTIN is typed in Master Data → Vendors & Applicators (stored
   upper case without spaces, and hidden together with the supplier's name from people who can't see supplier names).
2. Otherwise, the longest vendor name printed in the document, so "Sunrise Woodcraft" wins over "Sunrise".

When neither matches, the vendor is left blank and the note asks the person to pick one.

## Limits

- The first 20 pages of a PDF are read.
- A password-protected PDF is refused.
- A numbered item longer than 8 lines, or a row whose qty × rate doesn't equal its amount (other than by a
  discount on a one-line row), is missed. The total check in the note shows this.

## GST-inclusive rates and the vendor's own total
A document whose rates include GST (a proforma that says "Tax Inclusive") is read with each rate taken before GST
(5,750.00 → 4,872.88), so the PO adds the GST once. Rounding each rate to paise can leave the PO a paisa or two off the
document's total. When moving one line's rate by a few paise makes the PO's total exactly the document's, the reader does
that (`po_reader._settle_pennies`); it never adjusts more than a rupee and leaves a document with no total alone.
