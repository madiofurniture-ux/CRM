# Procurement: vendor quotation requests (RFQ)

Stock → **Procurement** (`/procurement`, record page `/procurement/:id`). Ask one or more vendors to quote, record what
each sends back, compare them side by side, and turn **only the chosen quote** into a vendor order
([Vendor Orders](VENDOR_ORDERS.md)). The quotes that aren't chosen stay on the request as Lost, Expired, Declined or
No response, the way Salesforce keeps an opportunity's other quotes when one is accepted.

Backend: `backend/vendor_rfq.py` (pure rules), "Vendor quotation requests" block of `server.py`, collection
`vendor_rfqs`. Screens: `pages/Procurement.jsx`, `pages/ProcurementRequestPage.jsx`, `components/procurement/`,
`lib/procurement.jsx`. Tests: `backend/tests/test_vendor_rfq.py`.

## A request

| Field | |
| --- | --- |
| `rfq_no` | `RFQ-YYMM-NNN`, given by the server |
| `title`, `description` (scope, sent to vendors), `notes` (internal) | |
| `respond_by` / `required_by` | when the quotes are wanted / when the goods are needed |
| `lines` | the items: description, qty, unit, W × H, specification. **Never a price** |
| `quote_id`, `lead_id`, `project_id`, `sale_id`, `customer_id` | what it is for; a quotation fills its lead, customer, project and division, a lead its customer and division |
| `responses` | one per vendor asked (server-owned) |
| `status` | Draft → Sent → Quotes in → Awarded, or Closed (server-owned) |

Started from a customer quotation (its page, or a lead's page: **Vendor quotes → Request vendor quotes**), the
quotation's current lines can be copied in (`copy_quote_lines`): description, typology / model no., qty, size and
specification, without the customer rate, the MRP or the landing cost.

A save (`PUT /vendor-rfqs/{id}`) can never touch the responses, the status or the award. Once Awarded or Closed only
the notes can change. A line a vendor has priced can't be removed.

## Each vendor's response

Not sent → Requested (sent) → Received (quote recorded) → Accepted / Lost / Expired; or Declined (the vendor won't
quote, or is ruled out); or No response (never answered when the request was decided).

- **Send on WhatsApp** opens click-to-chat with the request text (`GET …/context` `message`: the items, sizes,
  specification, site and dates; no customer name, phone or price) and marks it sent; **Mark sent** for other ways.
- **Record quote** (`PUT /vendor-rfqs/{id}/vendors/{rid}/quote`): a rate per item (× qty) or one total before GST, GST
  rate, billing share (half billing as on vendor orders: GST on the billed share only), their quote number, quote
  date, valid until, lead time, terms. Totals are worked out on the server (`vendor_rfq.response_money`).
- A received quote past its `valid_until` reads **Expired** while the request is open.
- **Declined** (`…/decline`, optional reason). **Remove** only before the vendor has quoted.

## Compare and choose

The **Compare quotes** tab (`vendor_rfq.compare`) shows the vendors who quoted, cheapest first: total with GST, before
GST, GST, lead time, validity, their quote no., and each item's rate with the lowest marked. LOWEST = the cheapest
live quote, FASTEST = the shortest lead time.

**Choose** (`POST /vendor-rfqs/{id}/award`, Vendor Orders create + edit grant):

- makes a vendor order through the normal create route: the vendor, the amount, GST and billing share, their quote no.
  (`quote_no`), the request's quotation / project / order / customer / division / site, status Confirmed (or as picked),
  promised date = today + lead time (else the request's `required_by`), and `rfq_id` pointing back;
- the chosen response reads **Accepted**; other quotes **Lost** (or **Expired**); vendors who never answered **No
  response**; Declined stays;
- once only (409 for a second choice); requests take turns per company (`_RFQ_LOCKS`);
- an expired quote needs a confirmation (`accept_expired`).

**Close without order** (`…/close`, optional reason) closes every response the same way with no winner.

## Who sees it

It rides the **Vendor Orders** grant (Role module `vendor-orders`, own / team / all scope by `by_user`, Role
divisions): a vendor's quote is the same landing price a vendor order carries. Supplier names follow the usual rule
(`view_supplier_names`; otherwise the vendor code). The quotation and lead pages show the **Vendor quotes** card only
to people with that grant. Attachments (`entity_type=vendor_rfq`) keep the vendors' own quotation PDFs.

## Not built yet

- A printable RFQ PDF and email sending (WhatsApp text and copy only).
- Reading a vendor's quotation PDF straight into a response (the PO reader could do it).
- An Activity tab (notes, tasks) on the request; History shows every change.
