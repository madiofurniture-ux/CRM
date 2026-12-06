# Every quotation belongs to a lead

jags (2026-12-01): "If someone starts with a quotation instead of creating a lead, how can that be fixed? Either make
the lead automatically, or make sure a quotation is always created from a lead first."

## The rule

A lead is the enquiry (Salesforce's Opportunity). Everything that follows it — quotations, the sales order, the
project, payments, P&L — is tied to it by `lead_id`. In Salesforce a Quote cannot exist without an Opportunity, but the
rep can still start from the Quote button. We do the same: the quick ways in (New Quotation, Store Walk, Quote Builder,
Architect Studio, a D&W survey) stay, and the lead is found or made when the quotation is saved.

We chose this over "quotations only from a lead" because the showroom team quotes on the phone in Store Walk and from
Architect Studio boards, where stopping to fill in a lead form (source, reference, first name / surname) would slow
them down, and a forced form gets filled with junk. The result is the same: no quotation without a lead.

## A new quotation (server.py `_quote_parent_lead`, run in `_link` on create)

1. A lead chosen by the screen (from a lead's page, `lead_id`) is used. It must exist (400 otherwise).
2. Else its project's lead, when the quotation is on a project that has one.
3. Else the customer's **open** lead sharing the quotation's division: the same customer card, else the same phone
   number; newest first (`quote_lead.pick_lead`, `open_only=True`). A closed (won / lost) lead is never reopened by a
   new quotation, and a name-only quotation never joins a lead by name.
4. Else a lead is made from the quotation (`quote_lead.lead_from_quote`): customer name, number, customer card, division,
   owner = the person who prepared it, the quotation's architect / referral, stage **Quoted**, Source from the company's
   own list (Architect / Referral when that is who brought it, else Other), `origin: "quotation"`,
   `origin_quote_id`. Lead flows run as for any new lead. The quotation's activity notes that the lead was made.

Finding or making the lead takes turns per company (`_QUOTE_LEAD_LOCKS`), so two quotations saved together for a new
customer share one lead. A quotation in another division is another enquiry and gets its own lead.

On an edit, a blank `lead_id` from a form never takes the quotation off its lead; a different lead must exist.

## Quotations saved before (Admin → Data check → "Quotations with no lead")

`GET /admin/quote-leads` previews, `POST /admin/quote-leads` runs, `POST /admin/quote-leads/undo` takes back the last
run (admin only; `quote_lead.plan`, recorded in `quote_lead_runs`). Each quotation with no lead joins, in order: its
project's lead, its sales order's lead, the customer's lead in that division (open first, else the newest closed one).
The rest get one new lead per customer card (else phone number) and division; a name-only quotation gets its own. A new
lead's date is its first quotation's, its stage Won when one of its quotations became an order or was won, Lost (with
the lost reason) when all were lost, else Quoted; flows don't run for these. Orders made from those quotations, and
their projects, still without a lead, get it too. Undo clears what the run set and removes the leads it made, unless
something else has been put on them since.

## A lead with quotations can't be deleted

`DELETE /leads/{id}` answers 409 while quotations, orders or projects carry its `lead_id` (`_lead_delete_guard`):
deleting it left them pointing at nothing. Mark it Lost instead. Quotations already pointing at a deleted lead
are not repaired automatically (a data fix the owner decides on).
