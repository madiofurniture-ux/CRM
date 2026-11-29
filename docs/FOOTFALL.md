# Visitor type and footfall

**Why:** the owner tracks walk-ins to see how many people come to the store, split by how they came:
regular walk-ins, people referred by an architect / a customer / Navaki, architects visiting on their own, and
visitors who came with their architect.

## Visitor type on every walk-in

Log Visitor opens with **Visitor type** (six choices, a 2-column grid on a phone). `visitors.visit_type`:

| key | Label | What else it needs / sets |
|---|---|---|
| `regular` | Regular walk-in | clears any referral link |
| `architect_referral` | Referred by architect | the architect (`reference_id`); `architect_came` false |
| `customer_referral` | Referred by customer | the customer who referred them (`referrer_customer_id`, picked with the customer search; Reference = their name) |
| `navaki` | Referred by Navaki | `referred_by: "Navaki"` |
| `architect` | Architect (on their own) | `visit_kind: "architect"` (unchanged behaviour: logged against the Architect, never a customer or a lead) |
| `with_architect` | Visitor with architect | the architect; `architect_came` true |

`server._shape_visit_type` (before `_shape_architect_visit` in `normalize_visitor`) checks the referrer is this company's
record and keeps the older fields in step, so lead conversion, Data check and the architect reports read the same
answer. A save without `visit_type` (older screens, the go-live import) keeps its fields and gets the type worked out
by `visit_types.derive`. Old walk-ins never need editing: reports use `visit_types.type_of`, which derives a missing
type (no referral → Regular walk-in; "Ar. …" Reference text → Referred by architect). A picked type wins, except that
a Regular walk-in whose phone is on a Navaki referral lead still counts as Navaki (as the Walk-ins report always did).
"Tag Navaki walk-ins" also sets the type on untyped / regular walk-ins.

A customer referral converts to a lead with Reference type `customer` and that customer's id.

The Visitors list shows the type as a pill (with the referrer under it) and filters by it (type dropdown and column
filter). A **Footfall report** button opens Analytics on this tab (`/analytics?tab=walkins`).

## Footfall report (Analytics → Walk-ins & footfall)

`analytics.walkins_summary` (`GET /api/analytics/hub/walkins?start=&end=&division=`):

- KPIs: Footfall (everyone, architects included) and one tile per type, each against the period before, plus
  Became leads (walk-ins with `converted_lead_id`).
- Trend: footfall stacked by type, by day / week / month (fixed colour per type, `TYPE_COLORS`; table view).
- Visitor types table: visits, before, share, leads, lead rate, quoted, ordered, order value (architects on their own
  have no conversion columns).
- Kept: "Where walk-ins came from" (Reference) and the Navaki list.

Date presets now include **Today** and **This week** (Monday to today) for every Analytics tab.
