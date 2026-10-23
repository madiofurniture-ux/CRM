# Why deals are lost

When a lead or a quotation is moved to a lost stage, the CRM asks why. The answers show up in Analytics → Leads
(*Why leads were lost*) and on the Sales Tracker dashboard (*Why quotations were lost*, per division). Managers can
then see whether deals slip on price, delivery time, a competitor or a stalled project.

## Rules

- **When it asks:** an edit that moves a lead or a quotation into a lost stage, meaning a terminal stage of the
  company's workflow that isn't a won one ("Lost" by default). It asks whether or not the company enforces its workflow
  gates. Without a reason the save is refused (400, `code: "lost_reason_required"`) and nothing is written.
- **What it takes:** `lost_reason`, one value from Master Data → Lists → **Lost reasons** (`picklists` key
  `lost_reasons`, checked like every other list), plus an optional `lost_note` (up to 500 characters). The server
  stamps `lost_at` and `lost_by` itself.
- **What it never blocks:**
  - creating a record already at Lost (CSV imports, go-live loads);
  - editing other fields of a lost record;
  - lost records saved before reasons were asked. These count as "Not recorded".
- **Reopening:** moving the record back to an open or won stage clears the reason. The next loss is asked afresh.
  The audit trail keeps the old values.
- **Company boundary:** another company's records answer 404, the same as every other edit.

Default reasons (a company edits its own list): Price too high · Bought from a competitor · Project postponed ·
Project cancelled · Budget changed · Delivery time too long · Design / product not suitable · Went with architect's /
contractor's supplier · No response from customer · Not a genuine enquiry · Other.

## Screens

One question for every way a deal is marked lost (`components/LostReasonDialog.jsx`: `LostReasonProvider` in App.js,
`useWhyLost()`):

- the Leads form;
- the lead's stage path ("Save closed stage");
- the Pipeline (dragging a deal onto Lost, or its edit form);
- the Quotations form.

The save goes once. If the server asks why, the question pops up and the same save is sent again with the reason.
Closing the question saves nothing. A lost lead shows "Lost: reason — note" under its stage path.

## Where it lives

- `server._lost_reason_gate`, called from `validate_stage`; fields on `LeadBase` / `QuoteBase` (`models.py`).
- `PICKLISTS["lost_reasons"]`, `PICKLIST_FIELDS` for `leads` and `quotes`.
- `analytics.lost_reasons`, used by `leads_summary` (table `lost_reasons`) and `division_tracker` (table `lost_reasons`).
- Tests: `backend/tests/test_lost_reasons.py`, `frontend/src/components/LostReasonDialog.test.jsx`.
