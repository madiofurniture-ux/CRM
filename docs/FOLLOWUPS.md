# Lead follow-ups: rules

* **Source of truth:** `leads.follow_up_date`. The single Follow-up task (`tasks`: `ref` = lead id, `ref_type` = lead, category Follow-up) mirrors it
  (`_sync_lead_followup_task`). There is one open follow-up per lead by design; scheduling again moves the date and the task follows. History of
  earlier follow-ups lives in the lead's timeline (`log`).
* **Ways to set it:** the lead form, the Follow-ups screen, or the date box on a timeline entry (`POST /log/lead/{id}` with `next_follow_up`).
  A timeline entry without a date never changes it. Clearing is done on the lead form (blank date removes the task); the timeline cannot clear.
* **Stored form:** always `YYYY-MM-DD`. Day-first text from older data ("31-12-2026") is read and stored as ISO.
* **Buckets (`operations.followup_buckets`, today = server date in IST):** overdue `< today`; today `= today`; upcoming `today+1 … today+7`;
  later `> today+7`; no date (blank or unreadable). Every open lead is in exactly one; Won/Lost are in none.
* **Retries:** a timeline submission carries a `request_id`; the same id arriving again is ignored, so a retry cannot double the entry or the task.
* **Access:** writing to a lead's timeline needs the Leads view right and the lead inside the person's own/team scope; setting a date also needs the
  edit right. Another company's lead is not found.

# Going cold

A queue of open leads and quotations that have had too little follow-up, so they're chased before they're lost.

- **Where:** Follow-ups → **Going cold** (`/follow-ups?bucket=going_cold`, `components/GoingColdPanel.jsx`).
- **API:** `GET /api/followups/going-cold?division=&assigned_to=&include_scheduled=&include_expired=`
  (`server._going_cold`, `operations.going_cold`).
- **Daily Planner:** the person's own deals, up to 8 (`GET /my-day` → `going_cold`). Daily Planner also carries
  their own overdue/due-today follow-up alerts the same way (`GET /my-day` → `alerts`, see `docs/NAVIGATION.md`
  "Folded into another screen") — Going Cold is staleness (no activity in days), Alerts is a due date, and the
  two stay separate signals even though both now surface on the one screen.
- It replaces the old "Inactive 14+ days" chip, which went by the last edit date. `GET /followups/summary` still
  returns `inactive` for older callers.

## Steps (days without meaningful activity)

| Step | Default | Shown as |
|---|---|---|
| `needs_attention` | 3+ days | Needs attention |
| `going_cold` | 7+ days | Going cold |
| `at_risk` | 14+ days | At risk |

- Under the first step, a deal is not on the list.
- An admin changes the steps on the screen ("Change the steps"), stored in `settings` key `going_cold`.
  - API: `GET` / `PUT /followups/going-cold/settings`.
  - Whole days from 1 to 365, each step longer than the one before.
  - Anything unreadable falls back to the defaults.
- Days are counted from the server's date in IST (`_ist_today`).

## Meaningful activity

Computed by `operations.record_activity` plus calls and tasks. The latest of:

- **Raising the record:** its business `date` (else `created_at`). A go-live import, or a walk-in typed in later,
  is not "new".
- **A timeline entry** (`POST /log/{lead|quote}/{id}`): a call (spoke or no answer), WhatsApp, customer reply,
  visit or note. Imported notes keep their sheet date. The system's own reminders (`kind: reminder`) don't count.
- **A stage change:** not the entry the workflow writes when the record is created.
- **A revised quotation:** `POST /quotes/{id}/revise` now stamps `revised_at`.
- **A call in the Call Log** to the customer: by lead id, customer id or phone (last 10 digits). Anyone's call
  counts; only its date is used.
- **A ticked follow-up task** linked to the lead or quotation (`completed_at`). It still counts when a new booking
  reopens the lead's one Follow-up task; it stops counting if someone unticks it.

What does **not** reset the timer:

- opening or reading a record;
- `updated_at` (any edit, and background jobs such as totals, links and data checks);
- booking a follow-up date: that is a plan, not contact.

Calls and tasks are read for the last 400 days only.

## What is on the list

- **Open leads:** not Won, Lost or Converted.
- **Open quotations:** not Won, Lost or Cancelled, not turned into a sales order, and not past their validity
  date.
  - Lapsed offers appear when **Show quotations past their validity** is ticked (`include_expired`). They are
    flagged "offer lapsed", with their own suggested step.
  - MADIO's D&W offers hold for 3 days and Furniture for 7, so by default a lapsed D&W or Furniture quotation
    leaves the queue early (an owner decision; see below).
- **A follow-up booked from today on** means the deal is planned, not forgotten: left out unless **Show ones with a
  follow-up booked** is ticked (`include_scheduled`). A missed booking (the date has passed) is shown and flagged.
- **No usable date at all:** left out, since there is nothing safe to count from.
- **One deal, one row.** A lead and its open quotations (by `lead_id`, else the same `customer_id`) share their
  activity. A cold deal is listed by its quotations, or by the lead when it has none.

## Each card

- Name, kind and number, all divisions, salesperson, stage, value.
- Last activity (what and when), days quiet, the step.
- The next follow-up (booked or missed).
- A suggested next step (`operations.next_action`: plain text, never acted on automatically).

Actions:

- **Open** the lead (the panel with its stage path) or the quotation; **Customer history** (`/customers/{id}`).
- **Call** or **WhatsApp**.
- **Log call / note:** the record's timeline, optionally with the next follow-up date.
- **Follow up tomorrow / +3 days / +1 week:**
  - A lead: `PUT /leads/{id}` `follow_up_date`. Its one Follow-up task (`_sync_lead_followup_task`) is created or
    moved, and is always assigned to the **lead's owner**, never to whoever booked it.
  - A quotation: `PUT /quotes/{id}` `next_follow_up`. It shows on the owner's Daily Planner and on Quote
    Follow-ups.
- **Change stage:** the normal save. Workflow gates apply, and Lost asks why (`LostReasonDialog`).

Nothing is sent to a customer, no stage changes by itself, and opening the screen or the planner creates no tasks.

Filters (on screen): step, division, salesperson, leads or quotations, stage, search (name, number, phone), and sort
(most days quiet, highest value, name).

## Totals and past losses

- **By step, salesperson and division:** leads, quotations and value.
  - A lead wanting several divisions counts in each of them (as in Analytics), but its value only in its main
    division.
  - Neither the division table nor the company total counts money twice.
- **Why deals were lost in the last 90 days** (leads and quotations, `lost_reason`, `analytics.lost_reasons`): shown
  separately, as context. It is not a claim about why the deals in the queue went quiet.

## Who sees what

- **Leads:** within the caller's Leads scope (own / team / all; own and team include unassigned leads).
- **Quotations:** as on Quote Follow-ups (`_quote_followup_scope`: admin all; a Role's scope; no Role = own).
- Someone with neither grant gets 403. Every read is company-scoped.
- Daily Planner: only deals the person owns.
- Values shown are the ones these people already see on Leads and Quotations.

Tests: `backend/tests/test_going_cold.py`, `frontend/src/components/GoingColdPanel.test.jsx`.
