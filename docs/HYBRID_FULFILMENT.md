# Hybrid quotations, automatic vendor POs and fulfilment

Modelled on Salesforce Revenue Cloud (order products with a fulfilment type) and Dynamics 365 Supply Chain
Management (sales lines with a delivery type, purchase requisitions, product receipts). Built on the CRM's own
objects: quotations, sales orders (`sales`), purchase orders (`purchase_orders`), goods receipts (`goods_receipts`),
the stock ledger and the Tally outbox. Code: `backend/fulfilment.py` (rules) and the "Hybrid fulfilment" block of
`backend/server.py`; schema contract `db/migrations/004_hybrid_fulfilment.sql`; tests
`backend/tests/test_hybrid_fulfilment.py`.

## Three kinds of line

| `behavior` | What it is | At confirmation | Goods in |
|---|---|---|---|
| `stocked_furniture` | a stock item or product set | the order holds the pieces (Reservation) | the invoice issues them (unchanged, docs/STOCK_FLOW.md) |
| `catalog_specification` | MAP finish, D&W opening: a specification, never stock | bought from its vendor on a PO; without a vendor it waits, or is marked supplied by our own team | received for the order, never shelf stock |
| `custom_requisition` | bespoke / vendor-sourced, with a vendor, agreed cost (`cost_rate`) and margin | bought from its vendor on a PO | as above |

One quotation and its order may mix all three. A line saved without a type (every line before this change) gets
one when read: a stock code or set is stocked, a D&W / MAP line (or one in mm, with a typology or wastage) is a
specification, anything else is a custom requisition. The vendor on a quotation line is a cost field
(`QUOTE_LINE_COST_FIELDS`): only people who may see landing prices see or set it, and it never reaches the sales
order's lines.

`GET /quotes/{id}/fulfilment-plan` is the availability and specification resolver: each line's type, for stocked
lines on hand / held / free now (never blocks the quotation), for specifications the resolved spec, and for bought
lines vendor, agreed cost and margin (cost viewers).

## Order lines and the order's status

Each order line is a `sales_order_items` row (unique per company, order and line), made on confirmation or the first
time the order is opened or saved. Its status:

`awaiting_stock` (stocked, not fully held) · `needs_vendor` · `pending_vendor` (on a PO, not all received) ·
`ready_for_dispatch` · `dispatched` · `installed` · `cancelled`.

The order's `fulfilment_status` rolls up from them: `awaiting_procurement` → `partially_ready` → `ready_for_dispatch`,
then `dispatched` (delivery challans Dispatched / Delivered, or stage Delivered) and `installed` (stage Completed).
`GET /sales/{id}/fulfilment` shows the lines, the roll-up, the POs raised and the last run.
`PATCH /sales/{id}/items/{item}` sets a line's type, vendor, agreed cost (cost viewers), HSN / SAC, or "supplied by
our own team" (`self_supplied`). A line already on a PO is changed on the PO.

## Raising vendor POs, once

When an order is confirmed (conversion, or a save in stage Confirmed / In Progress) and on **Generate Vendor POs**
(`POST /sales/{id}/generate-pos`), the bought lines that have a vendor and are not on a PO are grouped by vendor into
one **Draft** PO each (`sale_id`, `quote_id`, `project_id`; each PO line carries `sales_order_item_id`; rate = the
agreed cost; services keep their SAC). Someone checks and issues it; the ₹1,00,000 sign-off still applies.

Never twice:
- the run is an event in `fulfilment_outbox`, one open per order (unique `open_key`), claimed in one write; a failed
  run is retried at start-up (`fulfilment_outbox_sweep`), at most 5 times;
- each line is claimed (`po_claim`) in one write before its PO is made; the PO's `auto_key`
  (`order|vendor|claim`) is unique, so a run that stopped half-way finds its PO instead of making another;
- a line on a PO is never bought again when the order is edited: a changed qty is flagged `changed_after_po`, a
  removed line `removed_from_order`;
- a client can't tie its own PO line to an order line (`normalize_purchase_order`).

A cancelled or deleted PO hands its unreceived lines back, to be raised again.

## Goods receipt (GRN)

`POST /purchase-orders/{id}/receive` (also `/grn`) takes, besides the quantities, `vendor_invoice_no`, `bill_date` and
per line `actual_unit_cost` (cost viewers). For lines bought for an order:
- not put into a stock item: received for the order, no stock movement (a project's MAP batch doesn't swell the
  showroom's stock); put into a stock item: received and at once held for the order;
- the order line gets `received_qty`, `actual_unit_cost` (averaged over receipts), the vendor invoice numbers and its
  margin variance (`quoted selling price − actual unit cost` against the planned margin); fully received →
  `ready_for_dispatch`, and the order's roll-up follows.

Each receipt is logged on the goods receipt (`receipts[]`), and with a vendor invoice number a `vendor_bills` row is
kept (one per PO and invoice; goods / services value apart).

## Vendor payments

`GET|POST /purchase-orders/{id}/vendor-payments` (Cashbook grants): advance before the goods are in, part / balance
after; never past what the PO is payable (bill + cash part, less what was already paid, including older Cashbook
payments naming the PO). Out of a CRM wallet the wallet moves (a Cashbook entry with `vendor_payment_id`,
`pnl_exclude`: the PO is the cost). A Tally-linked wallet is refused (Tally records it). `request_id` makes a retry
record once. `POST /vendor-payments/{id}/cancel` reverses one.

## Tally

Vendor bills go as **Purchase** vouchers (goods to the purchase ledger, SAC services to the purchase-services
ledger, input CGST / SGST or IGST, the vendor credited bill-wise against their invoice number, HSN / SAC summary in
the narration) and vendor payments as **Payment** vouchers (against the bill, or as an advance), through the existing
outbox (kinds `purchase_bill`, `vendor_payment`; REMOTEID `madio-crm:purchase_bill|vendor_payment:<id>`). They are
queued automatically once Finance → Tally → Ledger mapping names `purchase_ledger` and the three input GST ledgers
(optional keys; older mappings still validate), and can be queued by hand (`POST /finance/tally/outbox/queue`). When
the connector reads Tally back, the CRM recognises its own: a purchase bill is linked (`crm_vendor_bill_id`), a vendor
payment's bank leg is tagged to it and not counted against the PO again. Connector 2.3 sends the purchase REMOTEID.

## Not in this round

Screens (order-line related list, Generate Vendor POs button, GRN cost / invoice fields, vendor payments list):
the APIs above are ready for them. Vendor orders (`manufacturer_orders`, D&W tracking) are not raised automatically.
