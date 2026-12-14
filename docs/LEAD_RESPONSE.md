# New leads nobody has contacted

Every new lead that comes in live gets a time by which someone should have called, messaged or met the customer. If
nobody has by then, the lead's owner gets a high-priority task that pops up on screen. If it is still waiting at the
second time, their manager is told the same way. Rules: `backend/lead_response.py` (pure). Wiring: `server.py`
"New-lead response clock".

## Which leads get a clock

| Where the lead came from | Clock | Why |
|---|---|---|
| The Leads form, Quick Add, the API (madio.in enquiries) | Starts | Nobody has spoken to them yet |
| A WhatsApp enquiry turned into a lead | Starts, unless someone already replied in the chat | |
| A contact card shared on WhatsApp | Starts | A referral: nobody has spoken to them yet |
| A call turned into a lead | Already contacted | The call was the contact |
| A walk-in turned into a lead | Already contacted | They came to the store |
| A lead made from a quotation | Already contacted | A quotation was made for them |
| A lead made straight into a later stage (e.g. Contacted) | Already contacted | Someone has worked it |
| Imports (CSV, Data Centre, go-live loads) | None | Old data, not new enquiries |
| Leads from before this change | None | The backfill can mark the ones already contacted |

The clock is two server-owned fields on the lead: `response_due_at` (the owner is alerted) and
`response_escalate_at` (the manager is told). A form or the API can't set them, nor `first_contacted_at`.

## Working hours

Times count working hours in India time only: by default 10 am to 8 pm, Monday to Saturday, with any holidays left out.
A lead at 11 am with 2 hours is due at 1 pm; a lead at 7:30 pm is due at 11:30 am the next working day.

## What counts as a first contact

Any of these, after the lead came in, sets `first_contacted_at` and closes any open alert task for it:

- a call logged in the Call Log, on the lead or on its number (an unanswered call counts: an attempt was made);
- a WhatsApp message a person sent to the number (not an auto-reply, a broadcast or a flow's template);
- a call, visit, meeting, WhatsApp or email entry in the lead's follow-up log (a plain note doesn't count);
- the lead moved on from its first stage (a move straight to Won or Lost doesn't count).

Contact is marked as it happens, and checked again from the records before anyone is alerted, so a path that didn't
mark it never causes a false alert.

## The check

`run_lead_response_checks()` runs every 10 minutes on the background loop (`_agent_task_dispatch_loop`). For each
company with the alert on, each open lead still waiting:

- at `response_due_at`: one task for the owner (`assigned_to`), priority High, category "Lead response", due now with
  a 0-minute reminder, so it pops up through the bell (`GET /reminders`). An unassigned lead goes to the escalation
  person, else the admins.
- at `response_escalate_at`: one task for the escalation person set in Business Settings, else the owner's manager
  (their Reports to), else the admins.

Each happens once (`response_alerted_at`, `response_escalated_at`) and is recorded on the lead's activity. A lead
that is won or lost is left alone.

## Where people see it

- **Leads list and board:** a "Not contacted" chip on the lead, amber in the last 30 minutes, red once overdue.
- **Leads list views:** a built-in "New, not contacted" view, most urgent first.
- **Daily Planner:** "Your new leads not contacted yet", from `GET /my-day` `not_contacted`.
- **Business Settings:** "New leads not contacted": on or off, the two times, working hours, working days,
  holidays, who is told, and "Mark older leads already contacted" (the backfill).

## API

| Route | Who | What |
|---|---|---|
| `GET /api/lead-response/settings` | Anyone signed in | The company's settings (defaults when none saved) |
| `PUT /api/lead-response/settings` | Admin | Save them; checked (the manager time must be later, hours 0.25 to 72) |
| `POST /api/lead-response/backfill` | Admin | Open leads with no clock: mark the ones already contacted. Safe to repeat |

## How Salesforce and Dynamics 365 do it

| | Salesforce | Dynamics 365 Sales | MADIO CRM |
|---|---|---|---|
| Response deadline | No lead SLA out of the box; built with a record-triggered Flow with a scheduled path (or the older time-based workflow) | SLA on the lead with a warning time and a failure time (SLA KPIs) | `response_due_at` and `response_escalate_at` on every live lead |
| Working hours | Business Hours and Holidays objects, used by the Flow | Customer-service calendar with business hours and holidays | Working hours, days and holidays in Business Settings |
| What stops the clock | Whatever the Flow checks, usually Status leaving "Open - Not Contacted" | The SLA's success condition, e.g. status or a field set | A call, a WhatsApp reply, a call or visit note, or a stage move |
| Alert | Task, email or in-app notification from the Flow | Warning and failure actions, often an email or a reassignment | High-priority task that pops up on screen |
| Escalation | Another scheduled path; often reassigns the lead | Failure action; often reassigns or tells a manager | Manager (or chosen person) gets a task; the lead keeps its owner |
| Work list | List view "Not contacted", Sales Engagement cadences | Sales accelerator work list, sorted by due time | "New, not contacted" view and the Daily Planner panel |

What we took: Dynamics' two-stage warning and failure on a business-hours calendar, and Salesforce's "not contacted"
list view. What we left out: reassigning the lead automatically on failure (both can). A manager who is told can
reassign it by hand; automatic reassignment can be added later if wanted.
