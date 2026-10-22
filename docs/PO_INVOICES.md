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

API: `POST /purchase-orders/{id}/invoice` (file → draft with `rows`), `POST /purchase-orders/{id}/invoice/{inv}/attach`
(`{use_invoice: [row numbers]}`), `GET /purchase-orders/{id}/invoices`, `DELETE /purchase-orders/{id}/invoices/{inv}`.
Code: "Vendor invoice against an existing PO" block in `server.py`, `po_reader.compare_invoice`,
`components/purchasing/PoInvoiceDialog.jsx`. Tests: `tests/test_po_invoice.py`.
