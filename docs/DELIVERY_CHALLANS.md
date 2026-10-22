# Delivery Challans

The document that goes with the goods to the customer's site. Raised against a
**sales order**, it carries **quantities only, no prices**, and has two
confirmations: staff confirm dispatch, and the customer confirms receipt.

Code: `backend/delivery_challans.py` (pure helpers + PDF), the "Delivery
challans" block in `backend/server.py`, `frontend/src/pages/DeliveryChallans.jsx`.
Tests: `backend/tests/test_delivery_challans.py`.

## Flow

```
Draft ──Confirm dispatch──▶ Dispatched ──Confirm receipt──▶ Delivered
  │                            │
  └──────── Cancel ────────────┘   (a delivered challan can't be cancelled)
```

- **Draft**: items and quantities picked from the order; still editable.
- **Dispatched**: staff confirm as the goods leave. A vehicle number or a
  driver's name is required. The challan gets a share link (`share_token`) for
  WhatsApp. From here only transport details and remarks can change.
- **Delivered**: the customer confirms receipt. Records who received the goods
  (required), their phone, the date, remarks (damages or shortages) and,
  optionally, a photo or PDF of the signed challan (`proof_*`, served only by
  `GET /delivery-challans/{id}/proof`).
- **Cancelled**: gives the quantities back to the order and switches off the share link.

## Partial deliveries

An order can have many challans. Each order line keeps a stable key (its
quotation line id), and a new challan offers only what is **still to deliver**:
ordered minus what is already on Draft, Dispatched or Delivered challans. Over-sending is
refused, and the check runs again at dispatch in case the order changed. Numbering and
these checks take turns per company (`_DC_LOCKS`).

Orders with no item lines (loaded from the go-live sheets) take typed lines
(item, quantity, unit) instead.

The order's `delivery_status` follows its challans and is server-owned
(`normalize_sale` drops any typed value): "" (nothing sent), Partly dispatched,
Dispatched, Partly delivered, Delivered. The Sales Register shows it under the
stage, and its truck button opens a new challan for that order.

## Stock

A challan does **not** move stock. Stock is issued by the tax invoice, as
before, so nothing is counted twice.

## Numbering and PDF

- `DC/26-27/0001`: one series per financial year. The prefix comes from the office
  settings `dc_prefix` (default `DC`).
- The PDF (`GET /delivery-challans/{id}/pdf`) uses the division's quotation
  branding (logo, address strip, colours). It shows deliver-to details, order and
  quotation numbers, vehicle and driver, then the items (group, description,
  specs, size, unit, qty) with the total quantity. It ends with "not a tax
  invoice" and the receiver's and authorised signatures. A delivered challan
  also prints who received it and when.

## WhatsApp link

`GET /api/public/delivery-challans/{token}` (no login) returns the PDF for a
Dispatched or Delivered challan. The unguessable token is the credential; the
company comes from the challan. After dispatch the screen offers "Send on
WhatsApp" with the items, the vehicle and driver, and the link.

## Access

Delivery challans use the existing `sales` permission (no re-granting): **view**
to see challans and PDFs, **create** to raise one, and **edit** to dispatch,
confirm receipt, edit or cancel. Own/team scope follows the order's `by_user`.
Menu: Delivery → Delivery Challans (`/delivery-challans`, `perm: "sales"`).

## API

| Route | What |
|---|---|
| `GET /delivery-challans?sale_id=&status=` | list |
| `GET /delivery-challans/order/{sale_id}` | order lines with ordered / on challans / delivered / pending, default address and phone, the order's challans |
| `POST /delivery-challans` | `{sale_id, lines: [{key, qty}] or typed [{description, qty, unit}], date, delivery_address, phone, contact_name, vehicle_no, driver_name, driver_phone, transporter, remarks, dispatch?}` |
| `PUT /delivery-challans/{id}` | edit (Draft: everything; Dispatched: transport and remarks) |
| `POST /delivery-challans/{id}/dispatch` | `{vehicle_no, driver_name, driver_phone, transporter}` |
| `POST /delivery-challans/{id}/deliver` | multipart: `received_by`, `received_phone`, `delivered_date`, `receipt_remarks`, `file?` |
| `POST /delivery-challans/{id}/cancel` | `{reason}` |
| `GET /delivery-challans/{id}/pdf`, `/proof` | files |

## Delivery person and step tasks

A challan names **our person delivering it** (`delivery_by`; default: Goods Receipts → Who handles stock →
delivery person, else the order's salesperson). Challans are a workflow (Admin → Workflows → Delivery Challans):
"pack and load" when drafted, "deliver and bring the signed copy" when dispatched, each a task on that person's
day that ticks itself off at the next step. See docs/STOCK_FLOW.md.
