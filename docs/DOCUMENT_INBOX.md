# Document inbox

Money → Document Inbox (`/finance/documents`, Cashbook permission).

Supplier bills, delivery challans and customer payment proofs (UPI or bank screenshots, cheque photos) are read by AI
into one review queue. A person approves each document against its purchase order or sales order, or sets it aside.

## How other CRMs do it

- **Dynamics 365 Business Central, "Incoming documents":** a PDF or photo comes in by mail or upload. OCR suggests the
  vendor and the figures. A person checks them and turns the document into a purchase invoice draft. Nothing is posted
  until someone posts it.
- **Salesforce (Intelligent Document Automation / Einstein Document Reader):** documents land in a review queue with
  the fields that were read. A reviewer approves them before a record changes.

MADIO follows the same pattern: read, suggest, a person approves, and the books change only on their own screens.

## Where documents come from

1. **Upload** (works now): a PDF or a photo (JPG, PNG, WebP, up to 20 MB), for example a bill someone got on their own
   WhatsApp. The same file uploaded twice is read only once.
2. **Business WhatsApp number** (after the Meta Cloud API is connected): photos and PDFs sent to the number are listed
   under "WhatsApp files not read yet", each with a Read button. The admin can switch on "Read new WhatsApp photos and
   PDFs as they come in". This is off by default. Anything auto-read that isn't a bill, challan or payment proof is set
   aside with a note.

Personal WhatsApp (including WhatsApp Web) can't be read by any CRM, so files from it are uploaded.

## What is read

Kind, sender, GSTIN, phone, document number, date, the PO or order number written on it, payment mode and reference,
line items, totals, and whether it mentions cash. The CRM then suggests the purchase order or sales order it most likely
belongs to (number on the document, vendor or GSTIN, phone, name, total, balance due). It also flags a document that
looks like one already in the inbox.

## Approving

- **Supplier bill:** pick the PO, from a suggestion or by typing the PO number. Approving makes the PO's vendor invoice
  draft. "Compare and attach on PO" then opens the usual attach screen, with the bill's lines beside the PO's.
- **Delivery challan:** linked to its PO. Goods are still received on the Goods Received screen.
- **Payment proof:** linked to its sales order (sales order or invoice number). The receipt is still entered on its own
  screen.

Approving never records a payment, receives stock or posts to the books. Every read, approval, rejection and reopen is
in the audit log.

## Who sees what

- Documents about cash (payment mode cash, or the document mentions cash), and suggestions of POs with a cash part,
  appear only for the administrator and the promoters (`view_cash`).
- Amounts and rates on supplier documents, and the supplier's file, appear only for people who may see cost prices
  (`view_cost`). Supplier names follow the "see supplier names" setting; otherwise the vendor code is shown.

## Cost and limits

- Each document is one Claude call. The model is `DOC_INBOX_AI_MODEL`, or else the PO reader's model. Every read logs
  its tokens and approximate cost in rupees. On Claude Opus 5.5 a photo costs about Rs 2-3 and a multi-page PDF more.
  A cheaper model can be set with `DOC_INBOX_AI_MODEL`.
- `DOC_INBOX_DAILY_LIMIT` (default 100) caps reads per company per day. Duplicates of the same file are free.
- Photos are shrunk to 1,600 px before reading.

## Files

Files are kept through the CRM's file storage (`storage.save`). Where storage would be wiped on restart (Render's free
disk), the file isn't kept and the reading still is; the screen says so.
WhatsApp files reuse the copy the WhatsApp link already keeps.
