# Amending a sales order after conversion

A quotation that became a sales order stays locked as the record of what was offered (`docs/LEAD_TO_CASH.md`
"Locked once it is an order"). When the customer changes what they are buying after that (one more sofa, a different
table, a better price, transport added), the change is made **on the order** as an amendment. Each amendment is kept.

## How staff amend an order

1. Open the order (Sales Register → the order, or the quotation's **Amend order** button / the link in its locked note).
   On the quotation builder a converted quotation's lines, totals and quick-add are read-only (a disabled fieldset;
   the server refuses the change anyway), and **Amend order** sits in its header and above its lines. Someone without
   amend access sees the lines read-only and is told to ask an admin or a Sales Manager.
   A line's details (picture, specification, model no.) still open from its row, read-only, on a computer and a phone.
2. Press **Amend order**.
3. Change quantities and rates, edit a line's name, take a line off (bin icon), **Add product** from stock or
   **Add typed line**. The order's discount (₹ or %), transport and deal price can change too.
4. The screen shows the new value, GST, what has been received and the new balance, worked out by the server as you
   type, plus anything that needs care (a line already on a vendor PO, a draft invoice that will be updated).
5. Write the reason (required) and press **Save amendment**.

The order's **Amendments** tab lists every amendment: number, who, when, the reason, the value before and after, and
line by line what changed. The order as it stood before each amendment is kept on the server (`sale_amendments`).
The order's Activity and the quotation's Activity both get a note ("Order amended").

## Who can amend

An administrator, or someone whose Role gives **Sales edit** on the order (within their scope and divisions) and the
special access **Amend sales orders** (`amend_sales`). Whoever has **Convert quotations to sales orders**
(`convert_quotes`, the Sales Manager Role) may amend too. Roles & Permissions → Special access sets it.

## What follows an amendment

| What | How it follows |
| --- | --- |
| Order value, GST in it | Worked out from the lines and terms like a quotation (`lc.quote_total`, the division's rounding and GST %) |
| Received / balance / status | The payments stay; balance and status follow the new value (`lc.sale_payment_state`) |
| Stock held for the order | More is reserved for a line that grew or was added; what a smaller or removed line no longer needs is released |
| Order lines' fulfilment | `_order_fulfilment_kick`: new lines are added, removed ones cancelled; a line already on a vendor PO is flagged (`changed_after_po` / `removed_from_order`), never re-bought |
| Draft tax invoice | Made again from the amended lines, discount and transport |
| Tax invoice raised later | Uses the amended discount and transport (`amend_totals`) |
| Project | Its value and GST follow (when they matched the order) |
| Sales incentives | Payouts still **Earned** are worked out again on the new value; Approved or Paid ones stay as they are |
| Quotation | Unchanged (it is what was offered); its Activity notes the amendment |

## What stops an amendment

- **An issued tax invoice** (Sent or Paid): raise a credit note for anything taken off, or cancel the invoice (its
  stock comes back), then amend.
- **Pieces already on a delivery challan** (Draft, Dispatched or Delivered): that line can't go below what is on
  challans, or be taken off, until the challan is cancelled.
- **More received than the new value**: record the refund first (a Refund payment), then amend.
- A cancelled order, or one typed in as a total with no lines (change its value with Edit).
- Someone else amended the order while you were working (reload and try again).

An edit form can't change a converted (or amended) order's lines, its value or the GST in it (`value`, `tax_total`) any more:
`normalize_sale` returns 409 and points to Amend order, for administrators too. An order typed in by hand (no quotation),
or one with no lines of its own (nothing to amend), keeps its editable value. The order's link to its quotation
(`quote_id`) can't be changed or cleared by an edit either, since clearing it would lift these locks.

## API

- `GET /api/sales/{id}/amend`: the editor's starting point (lines without landing prices, terms, what is on challans and
  POs per line, blockers).
- `POST /api/sales/{id}/amend/preview` `{lines, terms}`: totals, changes, warnings and problems; saves nothing.
- `POST /api/sales/{id}/amend` `{lines, terms, reason, base_amendment_count}`: saves the amendment.
- `GET /api/sales/{id}/amendments`: the history, newest first (Sales view).

A line sent with the id of one of the order's lines is that line with its name, quantity, rate, unit or size changed;
anything else is a new line. Landing prices and vendors (`QUOTE_LINE_COST_FIELDS`) are never taken from the screen.
Code: `backend/sale_amendments.py` (pure), `server.py` "Sale amendments", `frontend/src/components/AmendOrderDialog.jsx`,
tests in `backend/tests/test_sale_amendments.py` and `frontend/src/components/AmendOrderDialog.test.jsx`.
