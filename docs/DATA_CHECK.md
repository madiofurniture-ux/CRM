# Data check: leads and walk-ins tied to their customer and architect

**Code:**
- `backend/data_check.py`;
- `GET /api/admin/data-check` and `POST /api/admin/data-check/fix` in `server.py`;
- `frontend/src/pages/DataCheck.jsx` (Admin → Setup → **Data check**, `/admin/data-check`, admins only).

**Tests:** `backend/tests/test_data_check.py`.

## Why

The go-live load (docs/GO_LIVE_DATA.md) brings leads (the Navaki referral list) and walk-ins (the Visitors book) in
from MADIO's spreadsheets, where "who referred them" is only text: "Ar. Ramesh", "RK Designs". The load already linked
customers by phone (relations.backfill), but not architects.

## What it checks

| | Linked when |
|---|---|
| Lead → customer card | the lead's phone (last 10 digits) belongs to exactly one customer. Otherwise a **Prospect** card is made for it, as relations.backfill does for every lead and quotation. A lead with no phone, or a phone shared by several customers, is listed. |
| Walk-in → customer card | the phone belongs to exactly one customer. A walk-in with no card is normal until they become a lead or buy, so it isn't listed. |
| Lead → architect (`architect_id`, `architect_name`) | its reference (or that of the walk-in it came from) names exactly one architect. |
| Walk-in → architect (`reference_id`) | its reference names exactly one architect. |
| Project → architect (`architect_id`) | its quotation's (or order's) reference names exactly one architect. |

How a reference names an architect:
- Titles and trades are ignored: "Ar.", "Arch", "Mr", "Interiors", "Designs".
- The architect's name or firm matches exactly, or every word of the architect's name appears in the reference.
- With one word only ("Ar. Ramesh"), it matches when exactly one architect has that first name.
- Two possible architects, or a channel rather than a person ("Walk-in", "Google", "Navaki", "Referral"), match
  nobody.

The report also lists:
- "Ar. …" references that name nobody in Architects. Ticking them adds Architects cards, and their records are
  linked straight after.
- Leads that share a phone. These are shown only: merge them by hand.

## The fix

**Link everything** only fills empty links: an existing customer or architect link is never changed. It can be run
any number of times. Each run is in the audit log ("data_check_fix").

Every go-live load now also links architects right after it links customers.
