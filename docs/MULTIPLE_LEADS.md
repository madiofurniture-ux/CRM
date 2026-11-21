# One customer, many leads

A customer is the account; a lead is one enquiry. The same person can come back for another room, another division
or a new home, and each of those is its own lead with its own chain:

```
customer (one per phone number)
 ├─ lead A  (Furniture, living room)  → quotation → sales order → project → payments → incentives → Deal P&L
 ├─ lead B  (Furniture, bedroom)      → quotation → …
 └─ lead C  (D&W, windows)            → quotation → …
```

Every link below the lead is by `lead_id` (quotation `lead_id`, order `lead_id` / `quote_id`, project `lead_id` /
`sale_id`, incentives `quote_id` / `project_id`, `finance_lineage` Deal P&L), so two leads never share a quotation,
order or P&L. Each lead links to the same customer (`customer_id`, `relations.link` by phone).

## The duplicate alert (not a block)

Leads used to refuse a second lead on the same number ("A lead with this phone number already exists"). Now
(`server._alert_open_lead`, run from `normalize_lead` only when the number is new or changed):

| The number already has… | Saving another lead |
|---|---|
| no lead, or only closed ones (won / lost / any terminal stage of the lead workflow) | saves |
| an open lead in another division (e.g. Furniture open, this one D&W) | saves |
| an open lead sharing a division (or with no division) | 409 `open_lead_exists` with the open leads; saves when sent again with `confirm_new_lead: true` |

A lead being created at a closed stage (imports, history) is never asked. `confirm_new_lead` is never stored.
Another company's leads never count.

Screens: the Leads form, Quick add / Details (`FormDialog`) and the draft save show "This customer already has an
open lead" (`components/OpenLeadDialog.jsx`, `useOpenLeadCheck`): open the existing lead, or **Save as a new
enquiry**. The lead assistant says the number already has an open lead (never whose) and carries on; its save sends
`confirm_new_lead`.

## Starting a new lead for an existing customer

* Customer page → **New lead** (`/leads?new=1&customer_id=<id>`): the full form filled with the customer.
* Lead page → side card **Customer's other leads** (`GET /leads/{id}/context` `other_leads`, same scope as the lead)
  with **New**.
* The customer page always shows its **Enquiries** tab and a Leads count.

## Conversions

* Walk-in → lead (`visitor_to_lead`): joins the newest OPEN lead on the number (new divisions are added to it,
  `docs/VISITOR_DIVISIONS.md`); if every lead on the number is closed, a new lead is made for the same customer.
* Call → lead (`/calls/{id}/convert`) and WhatsApp → lead (`_lead_from_whatsapp`): the same rule (WhatsApp narrows to
  the conversation's division when it has one).
* WhatsApp inbound matching (`_lead_by_phone`): when a number has several leads, the single open one is the match.

Not changed: the customer journey / Record Chain screens (`GET /journey/{phone}`) are a per-phone view of everything
the customer did; the per-deal view is the lead page and Deal P&L.
