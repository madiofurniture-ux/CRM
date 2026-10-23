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

Open deals nobody has touched for a while, so they're chased before they're lost. Follow-ups → **Going cold**
(`/follow-ups?bucket=going_cold`, `components/GoingColdPanel.jsx`). The Daily Planner shows the person's own, up to 8
(`GET /my-day` → `going_cold`). This replaces the old "Inactive 14+ days" chip, which went by the last edit date.
`GET /followups/summary` still returns `inactive` for older callers.

* **Activity** (`operations.record_activity`) is the latest of:
  * the record's business `date` (so a go-live import, or a walk-in typed in later, isn't "new");
  * a timeline entry (system reminders don't count; imported notes keep their sheet date);
  * a stage change (not the entry the workflow writes at creation);
  * a call to the customer (Call Log by lead id, customer id or phone, anyone's call).
  
  `updated_at` is left out: background jobs touch it.
* **Cold** = an open lead or quotation idle for `days` or more (7 / 14 / 30, default 14) with no follow-up booked
  from today on. An overdue follow-up still counts as cold and is flagged.
  * Open leads leave out Won, Lost and Converted.
  * Open quotations leave out Won, Lost and Cancelled ones, and any that became a sales order.
* **One deal, one row.** A lead and its open quotations (linked by `lead_id`, else the same `customer_id`) share
  their activity. A cold deal is listed by its quotations, or by the lead when it has none.
* **Booking a follow-up** takes a deal off the list (it is planned, not forgotten).
  * A lead: its `follow_up_date` (Tomorrow / +3 days / +1 week).
  * A quotation: a timeline entry "Follow-up planned for …" with `next_follow_up`.
* **Who sees what** (`GET /followups/going-cold?days=&division=&assigned_to=`):
  * leads within the caller's Leads scope (own / team / all; own and team include unassigned);
  * quotations as on Quote Follow-ups (admin all; a Role's scope; no Role = own).
  
  Totals by owner and by division.
* Tests: `backend/tests/test_going_cold.py`, `frontend/src/components/GoingColdPanel.test.jsx`.
