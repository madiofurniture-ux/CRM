# Walk-in → lead: what comes across, and Reference

## Converting a walk-in (`POST /convert/visitor-to-lead/{id}`)
`backend/visitor_lead.py` (`lead_fields`) builds the new lead from everything the walk-in book holds:

| Lead field | From the walk-in |
|---|---|
| name, first_name, surname | name, first_name / surname (an older one-box name is split) |
| phone, phone_country_code | phone, phone_country_code |
| date (Enquiry date) | the walk-in's date (not the day Convert was pressed) |
| location | location |
| source | source; "Architect" when an architect is linked; else referred_by / reference text / "Walk-in" |
| reference, reference_type, reference_id | linked architect → `architect`; else `referred_by` (e.g. Navaki) → `partner`; else reference text; else the source |
| requirement | requirement (no longer only copied into remarks) |
| assigned_to / assigned_to_id, attended_by | attend_person / attend_person_id |
| value | ticket_value |
| remarks_history (+ remarks = latest) | the walk-in's dated remarks, and "Site visit: …" |
| customer_id, divisions / division, shortlist | as before |

When the walk-in joins a lead that already exists (same visitor or same phone), `blank_fills` fills only the fields that
lead has empty and sets its `visitor_id` if it has none. Nothing a person typed is ever overwritten.

## The chain: walk-in → lead → quotation
Every walk-in points at its lead (`visitors.converted_lead_id`, and the lead's `visitor_id`), every quotation at its lead
(`quotes.lead_id`), and all three carry the same `customer_id` (`tests/test_walkin_lead_quote_chain.py`).

- **Who may make the lead:** walk-ins **view** + leads **create** (the walk-in's own division still applies, `_division_ok`).
  It used to ask for walk-ins *edit*, which the sales Roles opened by "Open up sales access" didn't have, so Make lead failed
  for the sales team with a bare "Couldn't convert" (fixed 2026-12-07). The screen now shows the server's reason.
- **Walk-ins list:** a "Lead & quotations" column. A converted walk-in shows its lead (stage, opens `/leads/:id`) and each of
  that lead's quotations (number · stage, opens `/quotes/:id`); one not converted shows a labelled **Make lead** button.
  Data: `GET /visitor-links` ({visitor_id: {lead_id, lead, quotes}}; the lead and quotations only within the person's own
  scope / divisions; a login without Leads view gets the id only and sees "Lead").
- **Log Visitor:** **Save & make lead** saves the walk-in and goes straight to its lead page (Create quotation is there).
  The walk-in's name opens it for editing.

## Reference picker
A lead's Reference is text (`reference`, still required) plus an optional link: `reference_type` architect / customer /
staff / contact / partner and `reference_id` (the record's id; a partner is a name only). Screens: `components/ReferencePicker.jsx`
on the New / Edit Lead form and on the configured Details form (the server marks that field `picker: "reference"`;
`lib/forms.js` sends the link beside the text). Options: `GET /leads/reference-options?q=` (leads view; architects / customers /
referrer contacts only for a Role that may view them; customers only when searched; up to 8 of each). `normalize_lead`
(`_shape_lead_reference`) drops a link that isn't this company's record, clears the link when new text is typed without one,
and makes a picked architect the lead's `architect_id` while Source is Architect.

## Older leads
Admin → Data check lists leads made from a walk-in that miss what the walk-in has (`data_check.visitor_fills`, report
`visitor_fills` / `visitor_fills_count`); "Link everything" fills them (`fill_from_visitors`, empty fields only, re-checked in
the write).

## Create quotation
Lead page and the Leads list row offer Create quotation when the Role has Leads edit and Quotations create (what the server
asks); after converting a walk-in the toast offers "Open lead".

## Architects at the store
An architect can come to the store on their own or with a customer. The Log Visitor form asks **Who came in?**

- **An architect on their own** (`visit_kind: "architect"`): pick (or create) the architect. The server fills the walk-in's
  name and phone from the Architect record (`_shape_architect_visit`), never links a customer (`relations.link` skips it,
  even when the number is also on a customer card) and refuses to make it a lead (`visitor_to_lead` answers 400). The list
  shows an "Architect visit" badge and no Convert button.
- **A customer, with the architect**: pick the architect as Reference and tick "Architect came with the customer"
  (`architect_came`, kept only with an architect picked). Converting carries it to the lead (`architect_came`, the architect
  as `architect_id`, and a note "Came to the store with architect …"). Joining an open lead adds the architect only where the
  lead has none (`visitor_lead.architect_fills`, this company's architect only); the lead's own source and reference stay.

Either way the Architect record is marked `visited` and its `last_contact` moves up to the visit date (`_visitor_written`).
Reports: Analytics → Walk-ins counts architect-only visits apart ("Architect visits (on their own)") and shows "Came with an
architect"; the walk-in totals, conversion and the sales dashboard count customers only. Visitors has an "Architects" view.
Changing who came in is refused once the walk-in is a lead.

## Enter the architect once
The architect who brought (or referred) a customer is picked once and goes everywhere it's needed:

- **Log Visitor**: picking the architect as Reference moves Source from the default "Walk-in" (or blank) to Architect, and
  back to "Walk-in" when the architect is taken off; a source someone chose is never changed. Source Architect with no
  architect picked is refused ("Pick the architect in Reference (Architect)"), so the lead never arrives saying Architect
  with nobody linked.
- **New / Edit Lead**: picking the architect under Source Architect also fills Reference (when the Reference is empty, is the
  source repeated, or was the architect picked before); picking an architect in Reference fills Source (from "Walk-in" /
  blank) and the Architect box. The server does the same for any other caller: `LeadCreate` takes the architect as the
  Reference when Source is Architect and Reference is blank, and an edit that sets the architect fills an empty Reference
  (`_shape_lead_reference`, this company's architect only).
- **Joining an open lead**: the walk-in's architect goes onto a lead with no architect whether or not they came along
  (`visitor_lead.architect_fills`; "came with the customer" only when ticked). The lead's own source and reference stay.
  The convert answer carries `joined: true` and the screen says "Added to …'s open lead" instead of asking first.
- **Returning customers**: `GET /customers/search` rows carry `recent` (location, source, reference and architect from the
  customer's newest lead or walk-in, only from lists the person may view; `_customers_recent`). Picking the customer on
  Log Visitor or New Lead (also "New lead" on the customer page) fills the location and the architect / reference where still
  empty, with a note "From this customer's last …".


## Visit date

Walk-ins are often logged a day or more after the customer came to the store, so the walk-in's `date` is the day of
the visit and staff can set it: Log Visitor (and editing a walk-in) has a "Visit date" box, today by default, not
after today. When it differs from the day it was typed in, the form shows "Entered on …" (`created_at`).

- Server (`server._shape_visit_date`, called by `normalize_visitor`): stored as YYYY-MM-DD (day-first text is read
  and rewritten), refused when blank on an edit or after today in India (`_ist_today`), blank on create means today.
  An edit that sends the old value back leaves it as it stands (old rows aren't re-checked).
- `created_at` is when it was entered and is never changed by an edit (a PUT that sends it is ignored).
- Lists, the Today view, dashboards, footfall, analytics and the financial year already read `date`, so a walk-in
  logged late counts on the day it happened. Older walk-ins already carry the day they were entered as their date,
  so nothing is rewritten.

## Returning walk-ins

A walk-in typed straight in on Log Visitor (without "None of these — create new customer") has no customer record:
only a lead, quotation or project makes one (`relations.CREATES_CUSTOMER`). The customer search alone could
never find such a person again, so they were re-typed as strangers.

- **Search:** Log Visitor and New Lead call `GET /customers/search?q=…&include_walkins=true`
  (`CustomerResolver includeWalkIns`). After the customers, it lists people known only from a walk-in or a lead
  with no customer (`server._people_without_customer`): one row per number (the newest), numbers on a customer
  left out, architects' own visits never, only records the person may view (visitor / lead grants, own / team
  scope). Such a row has `id: ""`, `kind` `walk_in` | `lead`, `source_id`, `last_seen`, and is shown as
  "Walk-in · date · No customer record yet". Other callers of the search (referrer picker, Customer / Project
  picker) are unchanged: customers only.
- **Picking one** fills the form. On Log Visitor the save makes the customer (as "create new customer" does); on
  New Lead the lead's own save makes the Prospect customer.
- **Linking the history:** whenever a customer is made or saved (`_customer_written`) or made from a new lead /
  quotation / project (`relations.link`), `relations.link_earlier_walkins` ties walk-ins and leads with that
  exact number and no customer to it. Empty links only; a number on two customers links nothing (Data check).
- Tests: `backend/tests/test_walkin_customer_search.py`, `frontend/src/components/CustomerResolver.test.jsx`.
- **Quotation screens** (New Quotation, Quote Builder, Store Walk) use `CustomerProjectPicker includeWalkIns`: the same
  search lists "Earlier walk-ins · no customer record yet"; picking one opens New customer filled from it (nothing saved
  until "Add customer"). Hidden financial years stay hidden in lists, but neither search is limited by them: an old
  customer coming back this year is found on Log Visitor, New Lead and every quotation screen.
