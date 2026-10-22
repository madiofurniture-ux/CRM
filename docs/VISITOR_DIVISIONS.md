# Walk-ins wanting several divisions

A customer can walk in wanting MAP paints, furniture and doors & windows at once. **Interested in** on the visitor
form (Visitors → Log Visitor / edit) takes one or more divisions:

- Tap to pick or unpick a division.
- The first one picked is the **main** division; the ★ makes another picked one the main.
- The same picker is on the lead form.

## Stored fields

- `divisions`: every division wanted, in order.
- `division`: the main one (= `divisions[0]`), which every existing division filter and report already reads.

`server._shape_divisions` keeps the two in step on every visitor and lead save:

- Sending only `division` (older forms, imports) puts it first and keeps the rest.
- Names are checked by `_division_name`: MADIO's three under any known spelling ("MDW" → "D&W", "paints" → "MAP"),
  or a division the company configured in Business Settings.
- Values left unchanged are not re-checked.

## Converting to a lead

Converting a walk-in (`POST /convert/visitor-to-lead/{id}`) gives **one lead** with all of their divisions; its
main division is the walk-in's. If the customer already has a lead (same phone), that lead gains the divisions it
didn't have, and its main division stays. Quotations for each division are made from that one lead.

## Lists and reports

- Visitors and Leads show every division as chips, the main one highlighted.
- The division filters (Leads' division filter, Visitors' column filter) find a record under each division it
  wants.
- Analytics count a walk-in or lead in each of its divisions (`analytics._division_ok`).

Tests: `backend/tests/test_visitor_divisions.py`.
