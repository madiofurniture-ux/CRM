# Recycle bin, and what can't be deleted

Code: "RECYCLE BIN and what may be deleted" block of `backend/server.py`; screen Admin → Recycle bin
(`/admin/recycle-bin`, `pages/RecycleBin.jsx`, opens with the Audit Trail page grant, administrators only).
Tests: `backend/tests/test_credit_notes.py`.

## The recycle bin

Every record deleted through a list screen (`make_crud`'s delete) and every deleted payment is copied into
`recycle_bin` first (`_to_recycle_bin`: collection, record, label, who and when). Routine child rows are not kept
(`_NO_RECYCLE`: quotation lines, D&W openings, recent views, presence).

* `GET /recycle-bin[?collection=]` lists them newest first; `POST /recycle-bin/{id}/restore` puts one back exactly as
  it was (refused if a record with that id is there again). Both are admin-only and company-scoped.
* A restored payment counts towards its order / invoice again. A restored sales order does not hold its stock
  again (it was let go when the order was deleted): the response says so.
* Only the kinds in `_RESTORABLE` show "Put back"; anything else is "Kept for the record".
* The bin is cleared by the go-live data load like other business data. Nothing purges it automatically yet.

## What can't be deleted (cancel instead)

* **Invoice:** only a Draft that never took stock out and has no payments or credit notes. An issued or cancelled
  invoice keeps its place in the numbered series (`_invoice_delete_guard`). Cancel it, or raise a credit note.
* **Sales order:** not when it has money received, payments, invoices, purchase orders, vendor orders, delivery
  challans or a project (`_sale_delete_guard`). Move it to Cancelled (its stock is let go). Deleting an order with
  none of those lets go of its reserved stock (`_sale_after_delete`); before, the stock stayed held for ever.
* **Quotation:** not once it became an order (`_quote_delete_guard`).
* Projects were already admin-only and refused once they have an order or service tickets.
