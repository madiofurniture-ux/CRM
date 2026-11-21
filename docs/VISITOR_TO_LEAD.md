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
