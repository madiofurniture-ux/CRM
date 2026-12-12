# Customer statement (statement of account)

Open a customer and press **Statement**. It shows the customer's account for a
period, the way Tally prints a debtor's ledger:

- the opening balance;
- every sales order, tax invoice, credit note, receipt and refund, in date
  order, with a running balance;
- the closing balance, saying whether it's owed by the customer or paid in
  advance.

The period defaults to the current financial year (1 April to today).
**Print / Save PDF** prints it on the company letterhead (legal name,
address and GSTIN from Master Data → Company & GST), ready to send to the
customer.

## What counts

Nothing is counted twice:

| Line | Side | Rule |
|---|---|---|
| Sales order | Debit | The order's value before credit notes (value + credited). Its invoice is named on the line, not debited again. A cancelled order isn't debited (its receipts and refunds still show). |
| Paid as recorded on the order | Credit | Only for an order whose paid amount (from the go-live import, or typed in) is more than the receipts recorded against it: the difference, on the order's date. |
| Tax invoice with no sales order | Debit | Its total, Sent or Paid only (Draft and Cancelled are left out). Tally invoices are marked "from Tally". |
| Paid as recorded on the invoice | Credit | Only for an older invoice whose paid amount was typed in and has no receipt entry behind it, on the invoice's date. |
| Credit note | Credit | Issued credit notes; cancelled ones are left out. |
| Receipt | Credit | Customer payments In, with the mode (Cash for Direct Settlement) and UTR. |
| Refund | Debit | Payments Refund / Out, money paid back to the customer. |

On the same day, what's owed is listed before what settles it. All sums are
in whole paise, so the running balance and closing balance add up exactly.
Records are found by the customer's id, plus receipts and invoices linked
through the customer's sales orders.

**Who can see it:** like Receivables ageing, it needs view on Sales,
Invoices or Cashbook with access to everyone's records, because it totals
the customer's money whoever raised each record.

**Model:** Dynamics 365 Finance's customer account statement and Tally's
Ledger Vouchers for a debtor (opening, transactions, running balance,
closing). Salesforce has no standard statement outside Revenue Cloud.
Receivables ageing (who owes what, by age) is on the Outstanding page.

API: `GET /api/finance/customer-statement?customer_id=&start=&end=`.
Logic: `backend/customer_statement.py`. Tests:
`backend/tests/test_customer_statement.py`,
`frontend/src/components/finance/CustomerStatement.test.jsx`.
