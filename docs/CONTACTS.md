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

## Step 2b (next; needs the owner's go-ahead)



Retire the separate Customers and Architects lists so the card is the only record of a person:

With step 2a run, every person's records already share one id, so the screens can merge without rewriting links:

1. The Customers and Architects screens become filtered views of Contacts (role = customer / architect); their
   role-specific fields (customer stage, lifetime value; architect type, handled by) move onto the card.

2. New customers and architects are made only from a card ("Add a role"), so the separate create forms go.
