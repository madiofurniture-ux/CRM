# Data check: leads and walk-ins tied to their customer and architect

**Code:**
- `backend/data_check.py`;
- `GET /api/admin/data-check` and `POST /api/admin/data-check/fix` in `server.py`;
- `frontend/src/pages/DataCheck.jsx` (Admin → Setup → **Data check**, `/admin/data-check`, admins only).

**Tests:** `backend/tests/test_data_check.py`, `backend/tests/test_data_check_matching.py`,
`backend/tests/test_data_check_walk_ins.py`,
`frontend/src/pages/DataCheck.test.jsx`.

## Why

The go-live load (docs/GO_LIVE_DATA.md) brings leads (the Navaki referral list) and walk-ins (the Visitors book) in
from MADIO's spreadsheets, where "who referred them" is only text: "Ar. Ramesh", "RK Designs". The load already linked
customers by phone (relations.backfill), but not architects.

## What it checks

| | Linked when |
|---|---|
| Lead → customer card | the lead's phone (last 10 digits) belongs to exactly one customer. Otherwise a **Prospect** card is made for it, as relations.backfill does for every lead and quotation. A lead with no phone, or a phone shared by several customers, is listed. |
| Walk-in → customer card | the phone belongs to exactly one customer. A walk-in with no card is normal until they become a lead or buy, so it isn't listed; nor is one with no phone at all (counted only). |
| Lead → architect (`architect_id`, `architect_name`) | the walk-in it came from is already linked to an architect (that link wins); otherwise its reference (or the walk-in's) names exactly one architect. |
| Walk-in → architect (`reference_id`) | the lead made from it is linked to one architect; otherwise its reference names exactly one architect. |
| Project → architect (`architect_id`) | the lead it came from (the project's `lead_id`, or its quotation's / order's) is linked to an architect; otherwise its own `architect_name`, or its quotation's (order's) reference, names exactly one architect. |

Every architect link in the report says why: "the same name", "the same firm", "every word of the architect's name",
"the only architect with this first name", "the walk-in it came from is linked", "its lead is linked", "the lead it
came from is linked". A link already made on a record, or an architect id from another company, is never used.

### Why a lead or walk-in has no customer card

The phone field is read as typed (`data_check.phone_numbers`):

| Shown | Meaning |
|---|---|
| no phone number | the field is empty |
| phone has N digits, needs 10 | there are digits, too few to be a mobile (e.g. `98490 1234`). It used to say "no phone number". |
| several numbers in one field (…) | e.g. `98490 12345 / 98480 54321`. Customers with any of them are listed as possible. Link everything reads only the last number, so link these by hand. |
| another customer's other number | the phone is a customer's `alt_phone`. Link by hand: Link everything would make a new Prospect card. |
| phone shared by several customers | the cards with it are listed as possible |
| a customer card exists, not linked yet / no customer card yet | Link everything links it / makes a Prospect card |

**Link everything** makes a Prospect card (`data_check._make_prospects`) only when the phone is unambiguous: one number in
the field, on no customer's `phone` or `alt_phone`. Several numbers, a customer's other number, or too few digits get no
card: they stay in the list with the existing cards as candidates. `relations.backfill` is unchanged (the go-live load,
startup and `POST /admin/relations/backfill` still make their Prospect cards by their own rule, except for several
numbers: see below); Data Check calls it with `create_prospects=False`.

**A phone field with several numbers** is read by `relations.phone_numbers` / `single_phone`. `relations.backfill` and the
live link (`customer_by_phone`, Prospect cards made on a new enquiry) no longer link or create from one of them, such as the
last: the record stays unlinked and is listed here. One number written twice counts as one.

**A customer's other number (`alt_phone`)**: a lead or quotation on it no longer gets a second Prospect card from
`backfill` (the admin route, the startup run) or from a new enquiry saved live (`relations.customer_with_alt_phone`). It
stays unlinked and is listed here with the owner as the candidate. The go-live load itself writes no `alt_phone`.

Possible cards are found by phone only, never by name: two people with the same name are not the same person.

How a reference names an architect:
- Case, spaces and punctuation are ignored, and so are titles and trades: "Ar.", "Ar", "Ar.Name", "Arch",
  "Architect", "Mr", "Interiors", "Designs". "Arun" and "Archana" are names, not titles.
- The architect's name or firm matches exactly, or every word of the architect's name appears in the reference.
- With one word only ("Ar. Ramesh"), it matches when exactly one architect has that first name.
- Two possible architects (including two cards with the same name), or a channel rather than a person ("Walk-in",
  "Google", "Navaki", "Referral"), match nobody.
- A near spelling ("Gangadar" for Gangadhar) is never a match. It is shown as "similar" so a person can decide.

The report also lists:
- Architect references to choose by hand, with who they could be: several architects fit, or only part of a name
  was written ("Ar Suresh K" for Suresh Kumar: the same first name, the other words starting the architect's). They
  stay unlinked for a person to choose, and are never offered as new cards.
- "Ar. …" references that name nobody in Architects, with any similar names. Ticking them adds Architects cards, and
  their records are linked straight after. The server refuses a card for a name that already matches an architect
  or could be several (`architects_skipped`, with the reason), so ticking can't make a duplicate.
- Leads that share a phone. These are shown only: merge them by hand.

## Walk-ins

Before 2026-11-24 Link everything left walk-ins half done: only a walk-in whose phone already had a customer card got
linked, walk-ins never got their contact card here, and a walk-in was not tied to the lead made from it. Now
(`data_check.walk_in_leads`, `link_walk_ins`, `share_customers`, `contact_gap`):

| | Linked when |
|---|---|
| Walk-in ↔ its lead (`converted_lead_id` / lead `visitor_id`) | one side already names the other (the other half is filled), or the walk-in's one number is on exactly one walk-in (an architect's own visit doesn't count) and exactly one lead that is still open (a won or lost lead is never reused: Convert would bring it back for a new visit), and their divisions don't clash. Anything else on a lead's number is listed under "Walk-ins to tie to a lead by hand". |
| Walk-in ↔ customer card, through its lead | the walk-in and its lead are the same person: whichever has the card gives it to the other. Linking by phone runs first, so a lead whose walk-in has a card gets no Prospect card of its own. |
| Walk-in → contact card (`contact_id`) | after the customer links, the same link-up as Contacts → Link existing people (`server._contacts_link_existing`): an architect's own visit takes the architect's card, a customer's walk-in the customer's card, else the card with its number, else a new card. A walk-in with no name, no usable number (or several in one field), or an architect's visit with no architect picked is listed with the reason. |

A walk-in still has no customer card until they become a lead or buy, and that is not a gap: its contact card is
enough.

## The fix

**Link everything** only fills empty links (nothing is deleted or merged): an existing customer or architect link is never changed. It can be run
any number of times. Each run is in the audit log ("data_check_fix").

Every go-live load now also links architects right after it links customers.

## Integrity check

Admin → Data check → Integrity check shows every uniqueness rule (`server.INTEGRITY_INDEXES`: one lead per walk-in,
one order per quotation, each invoice / credit note / order / project / PO / vendor order / challan / ticket number
used once, one ledger row per split-receipt leg) with On or Waiting, and the records holding a waiting rule back
(`GET /admin/integrity`, links to the record page where one exists). After fixing them, Check again
(`POST /admin/integrity/check`) builds the rules that are now clear. Nothing is changed by looking.
