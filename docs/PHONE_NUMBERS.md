# Phone numbers

Every person record (walk-ins, leads, customers, architects, contacts) keeps its number the way Salesforce's phone
fields do with a country picklist: two fields that together are the international (E.164) number.

| Field | Holds | Example |
|---|---|---|
| `phone_country_code` | the calling code | `+91`, `+971` |
| `phone` | the national number, digits only | `9876543210`, `501234567` |

`+91` + `9876543210` = `+919876543210`.

## The one rule (`lifecycle.split_phone`)

Every save goes through `server._phone_for_country_or_400` → `lc.split_phone(raw, code)`; the screens mirror it in
`frontend/src/lib/phone.js` (`splitPhone`, `validatePhoneForCountry`) for instant feedback, the server decides.

- Spaces, dashes, dots and brackets are dropped.
- A number typed or pasted with its own `+<code>` / `00<code>` keeps that code when it is one we offer
  (`lc.KNOWN_COUNTRY_CODES` = `COUNTRY_CODES` in `lib/phone.js`): `+971 50 123 4567` saves as `+971` / `501234567`
  whatever the picker said. The picker's own code typed in front is dropped.
- `+91`: `919876543210` and `09876543210` are `9876543210`; it must be a real mobile (10 digits, 6-9 first).
- Any other code: a leading trunk `0` is dropped; 6-14 digits.
- Two numbers in one field are refused ("Enter one phone number"): the second person / number goes on a related contact.
- A saved number always carries its code, so an older record gains `+91` on its next save. An edit that leaves both
  the number and the code alone is never re-checked (`_phone_untouched`); changing only the code is (`_code_changed`).
- `lc.phone_e164(phone, code)` gives `+919876543210` (or `""`), `lc.normalize_phone_for_country` stays for callers
  that can't store a new code (it refuses a number carrying another country's code).

## On screen

- `components/PhoneField.jsx`: country code picker (+91 India first) beside the number, on every person form: walk-in,
  lead, customer (New / Edit Customer), architect, contact, the configurable forms, the quick "New customer" in
  `CustomerProjectPicker`, the showroom walk-in in `ClientPicker` and Store Walk, and "Add a contact" on records.
  Pasting `+971 …` moves `+971` into the picker (on paste or when leaving the box).
- Shown one way everywhere: `displayPhone(phone, code)` → `+91 98765 43210` / `+971 501234567` (lists, record
  highlights, related lists, pickers); a number that can't be read shows as stored.
- Click to call: `telHref(phone, code)` → `tel:+919876543210`, or `components/PhoneLink.jsx`.
- WhatsApp: `waNumber(phone, code)` (frontend) / `wa_compose.wa_number` (server) → `919876543210` for wa.me.

## Duplicates

Matching stays on the normalised number: the last ten digits (`lc.phone_key`, `contacts.norm_phone`,
`relations.norm_phone`), so `+91 98765 43210`, `09876543210` and `9876543210` are one person, as before. Numbers
shorter than ten digits (some Gulf numbers) are not matched automatically. Customers sharing a number are merged by
Contacts → set-up tools → duplicates (`docs/CONTACTS.md` "Duplicates").

## Finding a number

Stored numbers from before the country code was asked for (or loaded from spreadsheets / Tally) keep their old
typing ("+91 98851 62668", "098851-62668") until Data check → Phone numbers is run, so every lookup matches the
**digits**, not the text: `lifecycle.phone_regex(value, whole=True)` puts `\D*` between the digits (whole = the field
ends in that ten-digit number, for links and duplicate checks; `whole=False` = the digits anywhere, for search boxes).
Used by `relations.customer_by_phone` (a new walk-in / lead / quotation links the customer instead of making a second
Prospect card), `_open_leads_by_phone`, `_leads_for_quote`, `_customer_match`, the lead phone check, duplicates, the
activity timeline and the order-paid customer upsert. The screens' list searches use `lib/phone.js` `phoneMatches`.

Search boxes drop the country code (2026-12-07, "+91 85199 81203" didn't find an architect stored as 8519981203):
`lifecycle.search_digits` / `phone_search_regex` (frontend `searchDigits` / `matchesSearch`) keep the last ten digits
of a full number and take "+91" / "0091" off a part ("+91 85199" → 85199), so a number saved without its code is found.
Used by the header search, Contacts list (`phone_key` and `phone`), the Reference / architect picker
(`/leads/reference-options`, now by number too), project search, the Virtual Catalogue shortlist, and every list
screen's own search box (Architects now searches phone, Quotes, Sales, Invoices, Projects, Calls, Service, Delivery
Challans, Going cold, Vendors, WhatsApp lead link, `SearchSelect` pickers).

`GET /customers/search` (Search Existing Customer on Log Visitor / New Lead, the quotation customer picker) also finds
a customer through the records that carry the number and point at them (contact card, lead, walk-in, quotation:
`matched_by`), and with `people=1` lists someone on a lead / walk-in / contact / quotation with no customer card yet
(`kind`, `id` ""; picking fills name and number, the save links or makes the customer), only from lists the Role may
view. Names match every word as the start of a word, in any order. Log Visitor checks a number typed straight into
Phone the same way and offers "Use this customer". The header search (`GET /search`) finds customers, leads,
quotations, projects and architects by number in any typing, plus walk-ins and contact cards.

## Searching as you type

Every box that looks someone up by mobile number or name (Log Visitor, Calls, Leads, the customer/project picker, linking people on a profile) follows the same rules, in `frontend/src/lib/peopleSearch.js`:

- **Wait for enough to go on.** A number is searched from 4 digits, a name from 2 letters. Fewer than that matches half the book and only slows the screen.
- **A short pause before searching** (250 ms), so typing a whole number sends one search, not ten.
- **Only the newest answer counts.** When a newer search starts, the older one is cancelled, and an answer that still arrives late is thrown away. Before this, typing "9885", pausing, and finishing the number could show the "9885" list over the right one, because the shorter search came back last.
- **No full-screen loader.** Searches run in the background and show a small "Searching…" note under the box, so the form stays usable.

On the server, `/customers/search` reads each collection once for the whole list of up to 20 customers, instead of twice per customer for counts and twice more for their latest visit. A partial number or a name went from about 81 database round trips to 5. A full number still costs about 12. The answers are the same as before.

Next step if it is still slow on a big book: an indexed, normalized `phone_key` (last ten digits) on every collection that holds a number, so the match no longer scans each collection with a pattern. See `docs/PHONE_KEY_INDEX_PLAN.md`.

## Fixing older numbers

Admin → Data check → Phone numbers (`GET|POST /admin/phone-numbers`, `/admin/phone-numbers/undo`,
`backend/phone_cleanup.py`, runs in `phone_fix_runs`):

1. **Check** lists, per record type, how many numbers would change (with examples, before → after) and the numbers
   that need a person, each with the reason (two numbers in one field, too few digits, a landline, looks like a
   `+971` number saved under `+91`). Those are never changed by the run.
2. **Fix phone numbers** writes `phone` + `phone_country_code` (contacts also their `phone_key`) on every readable one.
   A record changed between Check and the run is skipped (the write matches the number it read).
3. **Undo last run** puts the numbers back as they were; a number edited since is left alone.

Quotations, orders and invoices keep the snapshot they were made with.
