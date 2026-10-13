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
