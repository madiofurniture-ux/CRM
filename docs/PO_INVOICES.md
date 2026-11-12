# Vendor invoice on a purchase order

Purchase Orders → open a PO → **Attach invoice**. Choose the vendor's invoice (PDF, Excel / CSV or a photo, read
exactly like *Read vendor document*, see `docs/PO_READER.md`). The CRM shows it beside the PO line by line; nothing
on the PO changes until **Attach invoice to PO**.

## The comparison

Each PO line is paired with the invoice line that bills it: a shared item code first ("10115021",
"15211034/110"), otherwise the description's words (singular / plural alike) helped by the same qty and rate
(`po_reader.compare_invoice`).

| Check | Means | Tick box |
|---|---|---|
| Matches | same qty, rate (after discount, within 0.5% or ₹1) and GST | — |
| Different | qty, rate or GST differ (highlighted) | *Use invoice figures*: the PO line takes the invoice's qty, rate, discount and GST |
| Not on invoice | a PO line the invoice doesn't bill | *Remove from PO*: never for a line already received |
| Not on PO | an invoice line the PO doesn't have | *Add to PO* |

The header shows the invoice's number, date and total against the PO total. Warnings: rates that include GST (taken
before GST, as in the reader), an invoice from another vendor or with another GSTIN, and an invoice number already
attached to a PO of the same vendor.

## Half-billed invoices: prices and costs

Vendors usually bill half of the real price, with GST at 18% on that half. For people who may see landing prices the
dialog adds **Landing cost of the stock** (`docs/PURCHASE_RECEIPT.md`, "Landing cost"):

- **Billed share.** A PO raised at the real price whose invoice bills the same items and quantities at one steady
  fraction of it (every rate within 3%, between 20% and 95%: `po_reader.suggest_billing_pct`) is flagged as half-billed.
  The rates are ticked to be taken from the invoice and the PO is set to be billed at that % (50 → each product's landing
  cost is its billed rate grossed up again). Change the % (Half billing / Full bill / any 1–100) or untick the rows if it
  isn't right. A PO that is already part-billed, or invoice lines that don't share one fraction, get no suggestion.
- **Charges.** Invoice rows that read as transport, freight, packing, loading, handling, insurance, courier,
  installation / delivery charges … (`po_reader.is_charge_description`, short descriptions only) are marked **Charge**
  and, when added to the PO, are spread over the products instead of becoming stock. Each row has an *Is a* box
  (Product / Charge) to correct that either way.
- **Other costs** not on the invoice can be added (label and amount), and *Spread … by* picks value, quantity or equally.
- **The landing prices are shown before you attach** (`POST …/invoice/{inv}/preview`, the same code as the attach): each
  line's billed rate, GST and landing cost each, the vendor's bill, cash part, real cost, the amount spread and the stock
  cost. What is saved is exactly what was shown.
- Attaching saves the billed share, other costs and spread with the ticked rows, in one PO update. People without
  landing-price access see none of this and can't set it.

## Attaching

- Only the ticked rows change the PO, through the PO's normal update: totals, half-billing figures, the approval
  gate and the activity history follow as for any edit. HSN codes missing on the PO are filled from the invoice
  either way (no money changes).
- The invoice is kept on the PO (`vendor_invoices`: number, date, amounts, who attached it and what it changed) and
  in `po_invoices`; its file is a Document of the PO (category *Invoice*, `entity_type=purchase_order`, private,
  opened through `GET /documents/{id}/file`). Without file storage (SharePoint) the figures are kept, not the file.
- **Invoices** on the PO lists them; one attached by mistake can be removed (the PO's lines stay as they are).
- An unattached reading is a draft: reading another file for the PO replaces it, and drafts older than a day go.

Permissions: the PO's own (`inventory` edit, own/team scope as for the PO). Audited: `po_invoice_attached`,
`po_invoice_detached`.

API: `POST /purchase-orders/{id}/invoice` (file → draft with `rows`; `po_billing_pct` / `suggested_billing_pct` for
landing-price holders), `POST /purchase-orders/{id}/invoice/{inv}/preview` and `…/attach` (`{use_invoice: [row numbers],
charge: {row: bool}, billing_pct, extra_costs: [{label, amount}], cost_split}`), `GET /purchase-orders/{id}/invoices`, `DELETE /purchase-orders/{id}/invoices/{inv}`.
Code: "Vendor invoice against an existing PO" block in `server.py`, `po_reader.compare_invoice`,
`components/purchasing/PoInvoiceDialog.jsx`. Tests: `tests/test_po_invoice.py`.

## An Issued PO and the sign-off limit
Attaching an invoice changes the PO through its own save, so the approval rule applies: a PO that is already **Issued**
can't be raised past the sign-off limit. The refusal tells the person to set the PO back to Draft, attach the invoice, get
it approved, then issue it again. To load stock without a PO see `docs/STOCK_DOCUMENT_IMPORT.md`.
