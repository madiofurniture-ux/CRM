# Bank / cash payment split on a sales order

How an order's **full value, GST included,** is to be paid: one part by bank (bank transfer, UPI, cheque) and the rest
in cash. The two parts always add up to the order value exactly, so the split never changes the order's value, its
taxable value or its GST, and no part of the order sits outside its tax invoice. It plans how the money arrives; the
customer receipts recorded against the order (the `payments` ledger) show how much of each part has come in.

Code: `backend/payment_split.py` (rules), server.py "PAYMENT SPLIT" (routes), `frontend/src/components/record/PaymentSplitCard.jsx`
(the card on the sales order page), `RecordPaymentModal.jsx` (UTR field). Tests: `backend/tests/test_payment_split.py`,
`PaymentSplitCard.test.jsx`.

## Salesforce and Dynamics 365

- **Dynamics 365 Finance**: a customer payment journal line per payment method (bank, cash), each settled against the
  same invoice; the invoice's open balance falls with every settlement.
- **Salesforce Revenue Cloud / Billing**: Payment records of different types applied to one invoice through Payment
  Line Invoices.

Both keep one invoice for the full amount and record each payment with its own method. This follows them: two planned
figures on the order, and each receipt keeps its own mode and reference.

## What it does

- **Sales order page → Payment split** (side panel): planned bank and cash parts, with received and due on each. Without
  a split it still shows the receipts so far by mode.
- **Set split / Change split / Remove**: only for people with special access `split_payments` ("Set payment split").
  Seeing the card needs `view_cash`. Since Dec 16 2026 both come only from an administrator account or a permission set
  (docs/ROLE_ACCESS.md "Landing prices and cash"); the accountant account type no longer carries them. Typing the bank part fills the cash part with the rest of the order value.
- **Record payment** takes a UTR / UPI reference or cheque number for a bank receipt (`payments.utr`). "Other" is shown
  as "Other (cash)", which is what this CRM calls cash (Direct Settlement).
- The UTR / reference shows on the order's payment rows ("Ref ...") for reconciliation.
- **Cash limit**: section 186 of the Income-tax Act, 2025 (section 269ST of the 1961 Act before 1 April 2026) allows no
  ₹2 lakh or more in cash from one person in a day, for one transaction, or for one event. The card warns when the cash
  part, or the cash received on the order, reaches ₹2 lakh. `POST /payments` returns `warnings` when a cash receipt
  takes the order's cash, or the customer's cash for that day across all orders, to ₹2 lakh or more (the form shows
  them). It warns; it doesn't block.
- If the order's value changes later (an amendment), the card says the split no longer adds up and asks for it again.

## API

| Route | |
|---|---|
| `GET /sales/{id}/payment-split` | plan, received / due per part, the order's balance and status, warnings, `can_edit` |
| `PUT /sales/{id}/payment-split` | `{bank, cash}`; 422 unless they add up to the order value; 403 without `split_payments` |
| `DELETE /sales/{id}/payment-split` | removes the plan |

The plan is stored on the order as `sales.payment_split = {bank, cash, set_by, set_at}`; ordinary sale edits can't write
it (`normalize_sale` drops it). Setting and removing are in the audit log. Someone with `split_payments` reaches every
order in the company; anyone else only the orders their Sales grant opens.

Receipts count by mode: Bank, UPI, Cheque (and NEFT / RTGS / IMPS / Card if ever used) are bank; Other and Cash are
cash. Refunds take their amount back off the part they were paid in.

## Not the same as Finance → Payments (`/finance/payments`)

The older Finance split settlement (`finance_payments`, `SplitPayment`) records GST only on its bank-transfer part and
can hide its "Other" part. This split is separate and doesn't use it: both parts here are part of the full GST order
value.

## Cash receipts are the admin's and promoters' (Dec 17 2026)

The owner's audit rule covers money coming in too. Without "view_cash":

- the receipts list (`GET /payments`) leaves out every receipt whose mode is Other or Cash;
- recording one (`POST /payments`, `POST /v1/payments`) or the Other part of a split payment (`POST /finance/payments`) is refused with "Cash receipts are recorded by the admin and promoters. Record this one by bank, UPI or cheque.";
- a cash receipt can't be opened, re-split or deleted by id (404, as if it weren't there);
- the Record payment boxes (orders, invoices, Payments & Tax Invoices) don't offer cash at all, and default to Bank.

The customer statement still lists cash receipts, because leaving them out would show those amounts as unpaid.

Salesforce does this with a restriction rule on the Payment object (the rows simply aren't returned to the user);
Dynamics 365 with a security role that has no read on that record type. We borrowed the "the row isn't there for
you" behaviour, rather than showing a locked row, so nothing hints at the cash part.
