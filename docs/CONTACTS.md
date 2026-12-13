# Contacts: one card per person, with roles (step 1 of 2)

Customers, architects / interior designers, people at vendors and referrers each used to be their own list with
their own copy of the person's name and phone. **Contacts** (Customers → Contacts, `/contacts`) is now the one card per
person; what they are to us is a **role** on that card:

| Role | Points at | Who may add it |
|---|---|---|
| Customer | `customer_id` → a `customers` row (quotations, orders and payments hang off it) | Customers create grant |
| Architect / Interior designer | `architect_id` → an `architects` row (Architect / Designer / Builder …) | Architects create grant |
| Vendor contact | `vendor_id` → a `vendors` row, plus their job there (`vendor_title`) | administrator or accountant (vendor names are theirs) |
| Referrer | `referrer_note` (a friend, a past client who sends walk-ins) | anyone who may edit contacts |

## How it works (step 1)

- **One card per phone number** in a company (`phone_key`, the last ten digits). People with no number each get
  their own card; a field holding several numbers matches nothing.
- **Customers and architects find their card themselves.** Saving a customer or architect anywhere (their own screens,
  conversions, imports through those routes) runs `server._contact_sync`: the record's `contact_id`, else a card with
  the record's own id, else a card with the same phone; failing all three a new card is made **with the record's id**.
  The card's name / phone / email / company follow the record. A record never takes over a card already linked to a
  different customer (or architect): it is left unlinked instead.
- **The card is the place to edit the person.** `PUT /contacts/{id}` also writes name, phone, email and company to
  the linked customer and architect, and from the customer on to its live copies (leads, projects, meetings), as a
  customer edit does. A customer's number stays unique.
- **Add a role** (`POST /contacts/{id}/roles`): Customer and Architect make the record through the very same create
  route as their screens (same checks, numbering, activity log), giving it **the contact's own id**
  (`server._PRESET_ID`, read by `make_crud`'s create). If a customer already exists with the number, that one is
  linked instead.
- **Existing people** (admin, "Link existing people" on the Contacts page; `GET|POST /contacts-backfill`): every
  customer and architect without a card gets one, by exact phone match only. A customer's card takes the customer's
  id; an architect with the same number joins it. Two customers with one number are never joined: the second is listed
  to check. A preview comes first; running it again changes nothing.
- **Access:** contacts ride the Customers and Architects grants (view either to see the list; a role's link is shown
  only to someone who may see that module). No new module, so no Role needs re-granting. Every query is tenant-scoped
  (`contacts` is in `TENANT_COLLECTIONS`).

Code: `backend/contacts.py` (rules, backfill plan), the "Contacts" block of `server.py`, `frontend/src/pages/Contacts.jsx`.
Tests: `backend/tests/test_contacts.py`, `frontend/src/pages/Contacts.test.jsx`.

## Step 2a: one id per person (built 2026-11-18)

Contacts → **Step 2: give each person one id** (admin; `GET|POST /contacts-align`, `POST /contacts-align/undo`;
`contacts.plan_alignment`, `server._move_person`). After step 1 a person can still have several ids: an architect added
first and the same person later added as a customer have two, with the card on the architect's. This run makes the
card, the customer and the architect share **one id**:

- **The customer's id is kept** (it is on quotations, orders, invoices, payments and the Tally link; none of those
  change). Someone who is not a customer keeps the architect's id.
- The card is re-keyed (only `customers.contact_id` / `architects.contact_id` point at it).
- A moved architect is re-keyed and every link to it follows: leads, tasks, meetings, projects and D&W surveys
  (`architect_id`), walk-ins (`reference_id`), catalogue shares, attachments (`documents` of type architect),
  people links and photos (`contacts.ARCHITECT_REFS` plus the people tables). Only the company's own records.
- Skipped and listed, never forced: a card whose customer or architect record is missing, or whose customer id is
  already some other architect's id.
- **Preview first, then run, then undo if needed:** every changed id and every rewritten link is kept in
  `contact_merges`, and "Undo last run" puts them back exactly. Take a backup before running it on production
  (`tools/db_backup.py`); running it twice changes nothing.

Tests: `tests/test_contacts.py` (re-key, links, another company untouched, undo, admin only).

## Step 2b: one screen for people (built 2026-11-18)

- **Contacts is the tab** (Sales and Delivery apps, `lib/apps.js`); **Customers and Architects sit on its strip**
  (`TAB_GROUPS.contacts`), and keep their lists for export, column filters and custom fields. Customer pages
  (`/customers/:id`) are unchanged and light the Contacts tab.
- **Filters show counts** (`GET /contacts-summary`); `/contacts?role=customer` / `architect` opens that view.
- **Each row shows its role details** (`server._with_role_details`): a customer's number, stage, division and value;
  an architect's type, who handles them and when they were last in touch.
- **A new person and their roles in one save:** New contact ticks Customer (main division) and / or Architect (type);
  `POST /contacts` with `roles` runs Add a role for each (same checks and grants). A role that is refused leaves the
  card made and says why (`problems`).
- **The architect's own fields are edited on the card** (type, handled by, last in touch, visited, remarks), saved
  through the Architects record (`PUT /architects/{id}`). Birthdays, photo and family / partner links
  (`PersonProfilePanel`) show on the card.
- **No admin step needed for new data:** customers and architects made outside their screens (Tally, the go-live
  load, a conversion that makes a customer, the data check) are linked to a card as soon as Contacts is opened
  (`server._contacts_autolink`, the same rules as "Link existing people").

Not changed: pickers, quotations, orders, permissions (Contacts still rides the Customers / Architects grants).

## Duplicates

Where they came from:

- **The same card twice.** The Contacts page asks for the counts (`GET /contacts-summary`) and the list
  (`GET /contacts`) together, and both linked up new customers at once (`_contacts_autolink`), so every customer
  made outside the Customers screen (the Tally refresh above all) got two cards with the same id.
- **One customer twice.** The Tally refresh matched a debtor ledger to a customer by GSTIN, then by name. A ledger
  named differently from the CRM customer ("R K Enterprises" for "Ravi Kumar") with no GSTIN came in as a new
  customer with the same phone number, and then got its own card.

What stops them now:

- Link-ups and card saves take turns per company (`_CONTACT_LOCKS`, `_tenant_turn`). The link-up plans inside its
  turn and never inserts an id that is already there.
- The Tally refresh also matches a debtor by phone (`_tally_customer_by_phone`: the one customer with that number,
  unless that customer is already tied to a different Tally ledger).
- The list shows a stored copy once, even before the clean-up runs.

Cleaning up what is there (admin, Contacts → Set-up and clean-up tools → Find duplicates;
`GET|POST /contacts-dedupe`, `POST /contacts-dedupe/undo`, `backend/contact_dedupe.py`):

1. **Customers sharing a phone number** are listed with the one to keep first. The kept customer is the CRM one
   before a Tally one, then the one with more records, then the oldest.
   - A pair is ticked when one came from Tally or the names agree.
   - A pair is left unticked when the names differ, or when each customer has its own Tally ledger (a refresh would
     keep both).
   - Merging a ticked pair points every record's `customer_id` at the kept customer: quotations, orders, invoices,
     payments, projects, leads, tasks and the rest.
   - Attachments, people links, the photo and the Tally ledger row follow too.
   - The kept customer fills only its empty details from the other, taking over the Tally ledger name, so the next
     refresh matches it. The other customer is removed.
2. **Repeated cards** (same id) fold into one.
3. **Cards for one person** fold into one, carrying every role: cards with the same phone number, or for the same
   customer after step 1.
   - The card kept is the one with the customer's id.
   - Customers and architects pointing at a removed card are moved to the kept one.
   - Two different customers, architects or vendor contacts on one number are listed for a person to check.

Every change is recorded in `dedupe_runs`: removed records, kept records as they were, and each moved link. **Undo
last clean-up** puts all of it back exactly, apart from anything saved since. Take a backup first.

## Contact record page (built 2026-11-29)

Contacts now works the Salesforce way: a **list view**, then a **record page** per person.

- **List view** (`/contacts`): a table (Name, Phone, Email, Company, Roles, Details) with search and role filters; a
  role filter with nobody in it (usually Vendor contact / Referrer) is left out. A row opens the record page; the old
  panel beside the list is gone.
- **Record page** (`/contacts/:id`, `pages/ContactPage.jsx`, `GET /contacts/{id}/context`): highlights (roles, phone,
  email, company, customer no. and value, architect type), actions Call / WhatsApp / Edit / New lead, and tabs
  **Related** (every lead, quotation, walk-in, order, project, invoice, payment, call, meeting, task, service ticket),
  **Activity** (history) and **Details** (the card's fields, each role with Add a role and the architect's own fields,
  birthdays and links, system information). Side column: Roles (links to Customer 360 and Architect 360), Leads,
  Quotations, Walk-ins, Orders, Projects, Meetings & tasks, Money.
- **What it lists:** for a customer, the customer page's own lists (`_context_records(_customer_match)`) plus walk-ins
  carrying the card's `contact_id`; for someone who is not a customer, their walk-ins and the leads, quotations,
  calls, meetings and tasks on their number that no customer holds (never money). Each list only as the person's Role
  opens that module.
- The customer page has a **Contact card** button (`contact_id`); the walk-ins list's "Contact →" lands on the record
  page.
- Customer form: Latitude / Longitude are no longer typed (the Google Maps link gives the place); saved values stay.

Tests: `tests/test_contacts.py` (record page), `pages/ContactPage.test.jsx`, `pages/Contacts.test.jsx`.

## Related contacts (built 2026-11-29)

Salesforce keeps one Contact per person and relates it to an Account with a role (Account Contact Relationship). The
CRM had three stores of its own for "another person on this record": a customer's `alt_contact_name` / `alt_phone`, an
architect's `alternate_contacts` [{name, phone}], and `record_contacts` rows (the "People" list in the Customer 360
drawer). Each other person is now their own card, related to the customer or architect:

- `contacts.relations` [{type: customer | architect, id, role, source, run_id?}]. `source` is `alt_contact`,
  `alternate_contacts`, `record_contacts` (moved by the run) or `manual` (added on a page).
- **Move them** (admin, Contacts → set-up tools, "Move alternate contacts and People"): `GET /contacts-related`
  previews, `POST /contacts-related` runs, `POST /contacts-related/undo` takes the last run back (a number that is not
  Indian is listed to add by hand, never re-labelled +91). The card is found by
  phone (one card per number), else made with no role; a person with no number is known by name on that record; the
  customer's / architect's own number is never related to themselves; a "People" row whose record has no customer is
  listed to look at. Planning is `backend/contact_relations.py` (pure); the run is kept in `contact_merges` with
  `kind: "related"` (the step 2a align routes skip those). Undo takes the run's relations off and removes a card it
  made only while that card still has no role, no relation and no walk-in. Running it again plans nothing.
- **By hand**: the Contact page's "Add related contact" (`POST /contacts` with `related_to` {type, id, role}; a number
  that already has a card relates that card, `POST /contacts/{id}/relations`), remove with
  `DELETE /contacts/{id}/relations/{type}/{record id}` (the card stays). Needs the edit grant of that record's module.
- Shown on the Contact page (Related contacts on the person's customer / architect, and "Related to" on the related
  person's page; `GET /contacts/{id}/context` → `related_contacts`, `related_to`) and on the customer page
  (`GET /customers/{id}/context` → `related_contacts`). A card's `relations` only show the record types the Role opens.
- **Hidden, never deleted**: the customer form's Alternate Contact Name / Phone, the architect form's Alternate Contacts,
  the "People" tab of the Customer 360 drawer, and the customer page's old "Contacts:" line. The values stay on the
  records (customer search still matches `alt_phone`), and an architect save sends its alternate contacts back as they
  were. The Customers list rows also lost Detailed edit, the projects / payments drawer and the Customer 360 drawer:
  each is on the customer page (open the row): Detailed edit (`/customers?details=`) and Customer 360 buttons.

Tests: `tests/test_contact_relations.py`, `pages/ContactPage.test.jsx`.

## Contacts on every record (built 2026-12-01)

jags: contacts were not added to or linked from quotations, walk-ins, sales or leads. Salesforce puts a Contact lookup on
the deal and lists the people on it as **Contact Roles**; the CRM now does the same.

- **Contact lookup** `contact_id` on leads, quotations, sales orders and projects (walk-ins already had it). Server-owned
  (`server._fill_contact_lookup`, run by `_link` on every save and conversion; `CONTACT_LOOKUP`): the customer's card,
  else the card on the record's number. A customer made by a new lead / quotation (a Prospect) gets its card at once,
  not only when Contacts is next opened. A record whose customer changes follows the new customer's card.
- **Contacts related list** on the lead, quotation and project pages (`components/record/ContactRolesCard.jsx`,
  `GET /records/{visitor|lead|quote|sale|project}/{id}/contact-roles`): the record's own Contact (Customer), its
  architect's card (lead / quotation Reference or `architect_id`; a walk-in's referring architect), people added to
  this record with a role, and people related to its customer. **Add** picks a card (search) or types a new person
  (one card per number) with their role on this record (`POST …/contact-roles`); × takes them off
  (`DELETE …/contact-roles/{contact}`; the card stays). Stored as a card relation of the record's type
  (`contacts.relations` {type: lead | quote | sale | project | visitor, id, role, source}). Reading needs the record's
  own view (scope, divisions, project participants) plus Contacts (Customers or Architects view); adding needs the
  record's edit. Each add / remove is on the record's history.
- **Contact page**: Related lists also hold the records where the card is the Contact, was added with a role, or is
  their architect (`_contact_role_records`), each row tagged with the person's role there (`contact_role`); "Related
  to" names those records. The Sales register shows Quotation, Contact and Architect links per order.
- **Existing data** (`_contact_lookups_backfill`, once per company at start-up, run key `contact-lookups-1`; admin
  `POST /contacts-record-links` runs it again): cards for customers / architects / walk-ins without one, the lookup on
  every lead / quotation / order / project without one, the architect on orders and projects from their quotation /
  lead, the "People" rows on a lead / quotation / order / project whose person has a card added to that record (also at
  the end of "Move alternate contacts and People", as part of that run, so its undo takes them off), and a project for
  every open order without one. Only empty fields are filled; running it again changes nothing.

### A sale always has its project

Converting a quotation already made the order and a delivery project; now the project (and the order) also carry the
deal's architect (`server._deal_architect`: the quotation's, else its lead's), so the project shows on the Architect
page and in Contacts, and the project page links its quotation, sales order and architect. A sales order typed in on
the Sales screen gets its project too (`_sale_created` → `_project_for_sale`, the same routine the go-live load uses).

Tests: `tests/test_contact_lookups.py`, `components/record/ContactRolesCard.test.jsx`.

## Customer → architect (built 2026-12-07)

Some architects were saved as customers. Like Salesforce "Change record type", **Change to architect** on the customer
page (and on the Contact card when it is a customer but not yet an architect) makes the same person an architect:
`POST /customers/{id}/change-to-architect` {type, firm, location, note}.

- Who: anyone who may edit contact information (the Customers or Architects edit grant, `_contact_grant("edit")`).
  From the Contact card the same change runs through `POST /contacts/{id}/change-to-architect` (the card's
  `can_change_to_architect`), so a Role with only the Architects grant can do it too.
- The architect record is the one already on the card or under the same number, else a new one with the card's id
  (one id per person); the card gains the Architect role.
- The customer record stays, marked `record_type: "architect"` + `architect_id` (banner on its page, "Architect" chip
  in the list). Every lead, quotation, order, invoice and payment keeps its `customer_id`: nothing is moved or deleted.
- A customer with no card yet joins the architect's card. Logged: a `record-type` entry ("Record type changed") on
  each of their leads' and quotations' Activity timelines (as the customer page lists them, `_customer_match`: linked,
  or unlinked on their number), a
  `record_type_changed` row in the record history (customer timeline) and the audit log. A second change answers 409.

**Many at once** (built 2026-12-13; jags: "a lot of architects are still tagged as customers"). Salesforce list-view mass
action: on the Customers list (table) and the Contacts list, whoever may edit contact information sees a tick box on
each customer that isn't an architect yet (Contacts: a card with the Customer role and no Architect role), a
select-all for the rows listed, and a bar "N selected · Change to architect · Clear". The dialog takes one Type for all
and an optional note, then shows a result per person: Changed (new architect record, or linked to the one under their
number), Skipped (already an architect, not a customer, the same person ticked twice) or Failed (with the reason).
`POST /contacts-bulk/change-to-architect` {customer_ids | contact_ids, type, note}, up to 200 a time
(`BULK_CHANGE_TO_ARCHITECT_MAX`); each person goes through `change_customer_to_architect` one after the other (same
grant, links kept, timeline entries), firm = their own company; one failure never stops the rest; one audit row with
the counts. Components: `components/BulkChangeToArchitectDialog.jsx`. Tests in `tests/test_customer_to_architect.py`,
`pages/Contacts.test.jsx`.

Contact information edits on the card (name, number, email, company, address) now reach both the customer and the
architect record with either edit grant (jags: everyone keeps contact information right); other fields keep their grants.

## Later





Retire the separate Customers and Architects lists so the card is the only record of a person:

With step 2a run, every person's records already share one id, so the screens can merge without rewriting links:

1. The Customers and Architects screens become filtered views of Contacts (role = customer / architect); their
   role-specific fields (customer stage, lifetime value; architect type, handled by) move onto the card.

2. New customers and architects are made only from a card ("Add a role"), so the separate create forms go.

## Walk-ins
Every walk-in carries `contact_id`, the person's card (`server._visitor_contact`, run after every walk-in save and under
the company's contacts turn):

1. a customer's walk-in: the customer's card (made through `_contact_sync` if the customer has none);
2. an architect's own visit: the architect's card;
3. else the card with the walk-in's number (`phone_key`);
4. else a new card with **no role yet** (name, number, location; `visitor_id` = the walk-in that made it). When the person
   later becomes a customer or architect, that card takes the role (one card per number).

A walk-in with no name or no usable number, and no customer / architect, gets no card. Existing walk-ins: "Link existing
people" (`GET|POST /contacts-backfill`, preview `visitors`, result `visitors_linked` / `visitors_left`) and opening Contacts
(`_contacts_autolink`) link them, oldest first so a returning customer's visits share one card; running it again changes
nothing. The Visitors list shows "Contact →" on a linked walk-in for people with the Customers or Architects grant.
Tests: `tests/test_visitor_contacts.py`.

