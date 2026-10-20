# Date fields: what each means, and where a default is right

Principle: a *record / transaction* date may start as today on a **new** record. A *scheduled, expected, completion, delivery, approval, follow-up or callback*
date must not be invented: it states something that has not happened or been agreed. Editing never fills a date.

| Screen / field | Meaning | Today (verified) | Default today? | Risk if defaulted |
|---|---|---|---|---|
| Lead `date` | Enquiry (record) date | today | Yes | none |
| Lead `follow_up_date` (new lead) | Scheduled follow-up | **today** (8cd9dcb) | **Owner decision** | every new lead is "due today" and gets a Follow-up task |
| Lead timeline "next follow-up" | Scheduled follow-up | blank | **No** | reschedules the lead on every note |
| Project `start_date` | Planned start | today (older behaviour) | Yes (already) | low |
| Project `target_date` | Expected completion | **today** (8cd9dcb) | **Owner decision** | a new project looks due at once |
| Project `completion_date` | Actual completion | blank | **No** | marks work finished |
| Project `next_payment_due` | Expected payment | blank | **No** | shows overdue tomorrow |
| Task `due_date` | Scheduled | **today** (8cd9dcb) | Owner decision | tasks pile up "due today" |
| Call `date` | Record date | today (server) | Yes | none |
| Call `callback_date` | Scheduled callback | today, **sent for every outcome** | Only for outcome *Callback* | fixed: server now stores a callback date only for outcome Callback |
| Invoice `date` | Transaction date | today | Yes | none |
| Invoice `due_date` | Payment due | **today** (8cd9dcb) | **Owner decision** | invoice is due the day it is raised (terms are usually 7–30 days) |
| PO `date` | Transaction | today | Yes | none |
| PO `expected_date` | Expected delivery | **today** (8cd9dcb) | **Owner decision** | misleading promised date |
| Manufacturer order `date` | Transaction | today | Yes | none |
| Manufacturer order `promised_date` | Promised delivery | **today** (8cd9dcb) | **Owner decision** | misleading promise |
| Manufacturer order `delivered_date` | Actual delivery | blank (stamped by server on Delivered) | **No** | marks delivered |
| Service `visit_date` (both forms) | Scheduled visit | **today** (8cd9dcb) | Owner decision | a ticket looks visit-scheduled |
| Meets `date` | Scheduled meeting | today | Yes (already; a meeting needs a day) | low |
| Petty Cash `date` | Transaction | today | Yes (already) | none |
| Money request `date`, transfer `date` | Transaction | today | Yes (already) | none |
| Project tracking `log_date`, survey `survey_date` | Record date | today | Yes (already) | none |
| Catalogues `valid_from` | Effective-from | blank | Owner decision | blank may mean "from now"; today makes it explicit |
| Payroll period start / end | Period boundary | blank | **No** (derive from the month) | wrong pay period |
| Quote `valid_until` | Expiry | server sets quote date + validity days | already right | none |
| Daily Planner date | View filter | today | n/a | none |

Not changed in this audit: every "Owner decision" row keeps its present behaviour until the owner chooses. The only behaviour corrected is
the call callback date (a defect: it was stored on calls that were not callbacks).
