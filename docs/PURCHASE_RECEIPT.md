# Purchase receipt: half billing, pictures from the vendor's PDF, receiving into stock

**Code:**
- `lifecycle.po_cash_part` / `po_net` / `po_payable`;
- `normalize_purchase_order`, `redact_purchase_order`, the "receive" routes and `_stock_item_from_po` in `server.py`;
- `po_reader.pdf_row_pictures` and `po_reader.item_from_line`;
- `frontend/src/pages/PurchaseOrders.jsx` and `frontend/src/components/purchasing/ReceiveGoodsDialog.jsx`.

**Tests:** `backend/tests/test_po_receipt.py`.

## Half billing (the cash part of a purchase)

Many vendors bill only part of the price, usually half, with GST on that part. The rest is paid in cash. A purchase
order records this with its **billed share** (`billing_pct`):

| Figure | Half billing example | Meaning |
|---|---|---|
| Subtotal, GST, grand total | ₹6,43,500 + ₹1,15,830 = ₹7,59,330 | the vendor's bill, as before |
| Cash part (`cash_part`) | ₹6,43,500 | subtotal × (100 / billed share − 1) |
| Real cost before GST (`landing_total`) | ₹12,87,000 | subtotal + cash part |
| Total to pay (`payable_total`) | ₹14,02,830 | vendor's bill + cash part |

- A new PO starts at 50% in the form ("Half billing" / "Full bill" buttons; any 1–100%). A PO saved without one, and
  every older PO, is 100%: fully billed, no cash part.
- Only people who may see landing prices (admin, accountant, "Can see landing price" in Role Manager) see or change
  the billed share and the three figures. Anyone else's save keeps them.
- The cash part counts everywhere a PO's cost is used, through `lc.po_net`: Company and Deal P&L, deal lineage, the
  project material cost in the CSV reports. The PO's balance (`GET /purchase-orders/{id}/payments`), the approval
  threshold and the project budget check use the total to pay (`lc.po_payable`). Cash paid from a wallet against the
  PO reduces its balance like any other payment.
- The PO PDF sent to the vendor shows the vendor's bill only.

## Landing cost: charges and other costs spread over the products

A stock item's landing cost is its real price before GST **plus its share of what it cost to get the goods here**.
`lifecycle.po_landing_units(po)` works it out per PO line (receive plan, new stock items and the invoice preview all
use it, so they cannot disagree):

- A **product** line = its billed value ÷ billed share (billed at 50% → × 2).
- A line marked **Charge** (`is_charge`: the vendor billed transport, packing, loading … on the bill) is not stock:
  its value, grossed up by the billed share like every other line, goes into a pool. Receive goods never offers it, and
  it counts as received so the PO can turn Received once every product has arrived.
- **Other costs** (`extra_costs`: transport paid in cash, unloading labour … a label and an amount each, up to 20,
  real amounts) join the same pool.
- The pool is spread over the product lines by `cost_split`: `value` (default: each line's share of the products'
  real value), `qty` (per unit) or `equal` (the same amount to every product line). A line's share ÷ its qty is added
  to each unit. Across the products, qty × landing cost adds up to the PO's real cost (`landing_total`) plus the
  other costs, to the paisa per unit. With no product line at all nothing is spread.

| Figure | Example (billed at 50%) | Meaning |
|---|---|---|
| Chair 2 × ₹10,000, Table 1 × ₹30,000, Transport ₹5,000 (charge) | real ₹40,000 / ₹60,000 / ₹10,000 | billed lines grossed up |
| Other cost: Unloading ₹2,000 | pool = ₹10,000 + ₹2,000 = ₹12,000 | charges + other costs |
| Landing cost each, by value | chair ₹22,400, table ₹67,200 | 40% / 60% of the pool added |
| `stock_cost_total` | ₹1,12,000 | `landing_total` + `extra_total` |

**It changes no money.** Subtotal, GST, the vendor's bill, cash part, payable total, the approval gate, P&L and the PO's
balance are exactly what they were: a billed charge was already part of the bill, and other costs are only counted in
the stock's landing cost (pay and book them through Money requests / Cashbook as before). `extra_total` and
`stock_cost_total` are server-computed. Like the billed share, `extra_costs`, `cost_split` and these figures are for
people who may see landing prices: anyone else's save keeps what is there and never sees them.

In the PO form: "Charge, spread over the products" under a line, "Other costs of getting the goods here" and "Spread
over the products by" beside the billed share, and a "Stock cost" line under the totals. Receive goods says how much is
being spread.

## Pictures from the vendor's PDF

"Read vendor document" (docs/PO_READER.md) also takes the product pictures printed beside each numbered item row
(and, in an Excel quotation, the pictures placed on each item's rows).
A picture belongs to the row whose serial number (the left-most column) is nearest to it vertically, within three
quarters of the usual row height; a letterhead logo belongs to no row.

- Each row's pictures (up to 4) are cleaned up like stock pictures (`pictures.prepare`) and kept in `po_pictures`.
- The PO line carries `picture_id` and a small `thumb`, shown beside the line.
- `GET /purchase-orders/pictures/{id}` returns the full pictures.
- A line can only point at this company's pictures.
- Photos and scans read by Claude come without pictures.

## Receiving goods into stock

On an Issued (or part-received) PO, **Receive goods** lists what is still to come. For each line, enter the qty that
arrived and where it goes:

- **Already linked** (the line has a stock code): the qty is added to that item.
- **Add to an existing item:** pick it. An item with the same model number is suggested.
- **New stock item:** made from the line, with these details to check:
  - code, continuing the company's most used series (MF-0643 → MF-0644, skipping codes in use);
  - name and model no (e.g. "SOFA 2516" / "2516");
  - category, matched to Master Data's stock categories;
  - MRP = landing cost × the division's catalogue markup (Master Data → Quotations), rounded up to ₹100.

  Taken from the line without asking: sizes (inches, stored in mm), colour / finish, HSN and GST %, unit; and from
  the PO: the vendor and division. The item gets the line's pictures (the first is the main one). Its landing cost
  is the billed rate after discount, grossed up by the billed share (billed at 50% → × 2). It is never typed.

How receiving works:
- Every line is checked before anything is saved. A code already in use, two new items with the same code, more
  than is still to come, or another company's item refuses the whole receipt.
- The line then keeps the item's code, so later receipts of the same line go to it without asking.
- Stock moves as a Receipt movement against the PO number (`_post_stock_move`), as before.
- The PO turns Received when every line is fully received.

API:
- `GET /purchase-orders/{id}/receive-plan` returns the dialog's suggestions. Landing cost is included only for those
  allowed to see it. Nothing is saved.
- `POST /purchase-orders/{id}/receive` takes `{lines: [{index, qty, item_id? | new_item?: {sku, name, model_no,
  category, mrp}}]}` and returns the PO plus `created_items`.

It needs Stock edit rights, plus Stock create rights to make new items.

### Topping up existing stock, the multiplier and unit conversion (2026-12-13)

- **Average landing price.** A line received into an item that is already in stock moves the item's landing price to
  the average of what was on hand and what arrived (`material_stock.average_cost`, as MAP material receipts do), and its
  margin follows. Before, a top-up kept the item's old landing price, so margins and stock value drifted from what the
  stock really cost. The Receipt movement carries the landing price per stock unit (`unit_cost`).
- **The multiplier.** MRP = landing price × the multiplier (1 to 20, rounded up to the next ₹100) for every new item,
  as before. Ticking **Also re-price existing items** applies it to the items this receipt tops up as well, on their
  new average landing price; each change is in the item's history and listed back (`repriced_items`). Unticked, an
  existing item's MRP is never touched.
- **Ordered in one unit, stocked in another.** Each line has "×" (stock units in one ordered unit: 1 box = 4 chairs,
  1 tonne = 40 bags) and the stock unit. Received quantities on the PO stay in the ordered unit; stock goes up by
  qty × the factor, at landing ÷ the factor each, and a new item is made in the stock unit. Both are kept on the line,
  so the next receipt uses them without asking (`per_unit`, `stock_unit`).
- **Match by name.** With no same-model item, the plan suggests an item of the PO's division with the same name (MAP
  materials have no model numbers).
- **A PO loaded from the vendor's invoice in Materials** (docs/MATERIAL_STOCK.md) can't be received here as well: the
  dialog says which receipt loaded it and the server refuses (409). Before, only a note warned about counting twice.

**Dynamics 365 / Salesforce.** Dynamics 365 Supply Chain posts a product receipt against the PO line, converts the
purchase unit to the inventory unit with a unit conversion, and values stock at moving average (or standard) cost;
the sales price is kept separately in trade agreements. Here the conversion and moving average follow Dynamics; the
multiplier stays as MADIO prices today (MRP from landing). Salesforce has no receiving or inventory of its own.

## Sign-off on a large purchase order
A PO whose payable total is above the sign-off limit (`lifecycle.PO_APPROVAL_AMOUNT`, ₹1,00,000) carries
`approval: "pending"`: it can be saved as Draft but not Issued. The PO form shows a **Needs sign-off** banner with
**Approve** / **Reject** for people with the Stock *approve* grant (administrators, the accountant); everyone else is told
to ask them. The list shows a "needs sign-off" mark beside the status. After Approve, set the status to Issued and save.
Changing the total afterwards asks for sign-off again. (`POST /purchase-orders/{id}/approve`; the button was missing until
2026-11-12, so a large PO could not be issued from the website. Approval *processes* built in Flows are separate.)

## PO status and the vendor's invoice (Dec 17 2026)

- **Received** is set by Receive goods when everything on the order has arrived. The PO form no longer offers it,
  and the server refuses it on an edit (a new PO imported from past records may still be saved as Received).
- **Cancelled** is refused once any goods from the order are in stock; return or adjust that stock first.
- **Receive goods** asks for the vendor's invoice number and bill date. Both go on the receipt note and the vendor
  bill it makes, so the bill can be matched to the vendor's invoice later.

Dynamics 365 sets a purchase order to Received from the product receipt and blocks cancelling a received line;
Salesforce has no purchasing of its own (it comes from apps such as Rootstock). Borrowed: the Dynamics rule.
