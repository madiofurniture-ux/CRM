# Credit notes and sales returns

A credit note is raised when goods come back, or an amount is taken off, after a tax invoice was issued.
Rules: `backend/credit_notes.py`. Routes: "Credit notes" block of `backend/server.py`. Screen: Tax Invoices → the
↶ button on an issued invoice (`CreditNoteDialog` in `frontend/src/pages/Invoices.jsx`). Tests:
`backend/tests/test_credit_notes.py`.

## What a credit note does

* It goes against one invoice that is **Sent or Paid** (never a draft, a cancelled one, or one from Tally) and is
  issued in one step with its own number, `CN/26-27/0001` (one running series per financial year).
* Each line is an invoice line at the quantity coming back: same rate, discount and GST rate, so it reverses exactly
  what the invoice charged (`lc.invoice_totals`, rounded to the rupee). A line can't be credited past what is left
  (invoiced − credited by its live credit notes).
* **Stock:** lines marked "Back in stock" (the default for stock items) post a `Return` movement
  (`ref_credit_note_id`), but only when the invoice took the stock out. Untick it for damaged pieces.
* **Money:** the invoice's `credited` goes up, so its balance is `total − credited − paid`
  (`lc.invoice_payment_state(..., credited)`). For an invoice raised from a sales order the order's `value` (and
  `tax_total`) go down by the credit and `credited` records it, so the order balance, Deal / Company P&L and the
  Sales Tracker show the sale net of the return. P&L counts it in the order's own month.
* **Refund due:** money already received beyond what is now owed is shown on the dialog (`refund_due`). Pay it back
  and record it as a **Refund** payment against the order (or the invoice).
* Cancelling a credit note undoes all of it (stock out again, the amount owed again). It stays in the series as
  Cancelled. An invoice with live credit notes can't be cancelled until they are.
* Rides the invoice grant (`invoice-gen`: view / create / edit for cancel) and its own / team scope.

## Refunds against an order

A Refund payment against a sales order now takes its amount off the order's `paid` (before, it was recorded but the
order kept the money as received). Such refunds carry `sale_paid_applied: true`; deleting an older refund without it
adds nothing back (`_sale_paid_effect`). `POST /v1/payments` follows the same rule.

## An issued invoice is locked

Once an invoice is Sent or Paid its number, date, buyer, GSTIN, place of supply, order link and lines can't change
(`_refuse_issued_invoice_change`); a form resending unchanged values is fine. Notes, due date, phone, address and
"by" can still be edited. It can't go back to Draft. To change it: a credit note, or Cancel (its stock comes back)
and raise a new invoice.

## Not built yet

* Sending credit notes to Tally (CRM invoices can be queued to Tally; credit notes are not yet).
* A credit for a price change with no goods coming back is done today as a line credit; an "amount only" credit
  note is a follow-up.
