# Bulk actions

Tick rows on a list and change them together:

| List | Actions | Endpoint |
|---|---|---|
| Leads | owner, stage, follow-up date, team | `POST /leads/bulk` |
| Follow-ups (its rows are leads) | follow-up date, owner | `POST /leads/bulk` |
| Walk-ins | who attends, stage | `POST /visitors/bulk` |
| Quotations | owner, stage (not Won) | `POST /quotes/bulk` |

All four use the same bar (`components/BulkActionBar.jsx`) and the same server runner (`_run_bulk`).

## On the screen

- A tick box on every row of the Leads table, and one in the header for every lead on the page. Ticks are kept while
  you move between pages; a new search, filter or sort clears them.
- With every lead on the page ticked, "Select all N that match" ticks every lead the filters match (up to 2,000; past
  that the bar says only the first 2,000 are ticked and asks you to narrow the filters).
- Pick the action and its value, press Apply, and confirm. The confirm line names the count and the change, because
  there is no undo in one step.
- Moving to a lost stage asks for the lost reason in the bar, and every lead gets that reason.
- The result says how many changed, lists each lead that was skipped with the reason, and lists customer messages
  that were held back. Leads that changed are unticked; skipped ones stay ticked so you can fix and try again.

### Walk-ins, Quotations and Follow-ups

- These lists load every row that matches, so the header tick box ticks every row shown, and there is no separate
  "Select all that match". A tick on a row that a new search or filter hides is dropped.
- Follow-ups lists leads, so its bar is the Leads bar with two actions: set the follow-up date and change owner.
  "Select all N in this list" ticks every lead in the bucket. Going cold and Payments overdue have no tick boxes.
- Quotations doesn't offer Won: a quotation is won one at a time with Convert to Sale, which builds the sales order.
  The server refuses Won with that message too. Lost asks for the lost reason, as on Leads.
- Tick boxes show only with the list's edit grant (Leads, Visitors or Quotations).

## The API

`POST /leads/bulk` with `{ids, action, value, batch_id?}`:

| action | value | what happens |
|---|---|---|
| `owner` | a staff account id | `assigned_to` / `assigned_to_id` change; the lead's open tasks that were the old owner's or nobody's move too |
| `stage` | a stage, or `{stage, lost_reason, lost_note}` | the normal stage change, with the workflow's gates |
| `follow_up` | `YYYY-MM-DD` | the follow-up date, and its Follow-up task |
| `team` | a team id | `team_id` |

At most 200 ids a call. The screen sends a larger selection in turns of 200 and passes the first answer's `batch_id`
on, so the whole change is one batch. The answer is
`{batch_id, action, done: [{id, name, tasks_moved?}], skipped: [{id, name, reason}], held_messages: [...], done_count, skipped_count}`.

`POST /visitors/bulk` takes `owner` (sets `attend_person` / `attend_person_id`) and `stage`. `POST /quotes/bulk`
takes `owner` (sets `by_user` / `by_user_id`) and `stage`. Any other action is refused as "Unknown action." The
answer has the same shape; only leads report `tasks_moved`.

`GET /leads?page=1&…&ids_only=1` answers `{ids, total, capped}` for the list's current filters, in list order.

## Rules

- Each record is saved through the same path as one edit of its list (the rules below say "lead"; walk-ins and
  quotations follow their own list's grant, scope, divisions and workflow the same way).
- Each lead is saved through the same path as one edit (`make_crud`'s update): the Leads edit grant, the person's own
  or team scope and division, picklists, stage gates and required fields, the follow-up task sync, stage history,
  workflow rules, flows and the audit trail. A lead outside your scope is reported as "Not found, or outside what you
  can change", the same as for one edit.
- A lead that already has the value is skipped as "Already set", so nothing runs for it.
- Giving leads to someone outside your team needs all-records access to Leads. The new owner must be an active
  account in the company.
- Every audit entry of one bulk change carries the same `batch_id`.
- Customer messages are held back during a bulk change: a flow's "Notify the customer" and "Send a WhatsApp
  template" steps, and a workflow rule's customer message, are not sent and are listed in the answer and in the flow
  run's log. Internal steps (tasks, alerts, field changes) still run. One stage change can't send 200 WhatsApp messages.

Code: `backend/bulk_actions.py` (request checks, actions per list), `_run_bulk`, `_BULK_LISTS` and `_BULK_BATCH` in
`server.py`, `frontend/src/lib/bulk.js`, `components/BulkActionBar.jsx` (shared), `components/LeadBulkBar.jsx`
(Leads, Follow-ups), `components/ListBulkBar.jsx` (Walk-ins, Quotations), `hooks/useBulkStaff.js`.
Tests: `backend/tests/test_bulk_leads.py`, `backend/tests/test_bulk_walkins_quotes.py`, `frontend/src/lib/bulk.test.js`,
`pages/Leads.bulk.test.jsx`, `pages/Visitors.bulk.test.jsx`, `pages/Quotes.bulk.test.jsx`, `pages/FollowUps.bulk.test.jsx`.

## How Salesforce and Dynamics handle it

| | Salesforce | Dynamics 365 | MADIO |
|---|---|---|---|
| Change owner | Mass Transfer, with an option to move open activities | Assign on selected rows | Change owner, open tasks move with the lead |
| Other fields | Inline edit of many rows in a list view | Edit on selected rows | Stage, follow-up date, team |
| Won quotes | Closed Won can be mass-set on opportunities | Win Quote is one quote at a time | Won one at a time (Convert to Sale) |
| Rules | Validation rules run per record | Business rules run per record | Same save path as one edit, per lead |
| Failures | Lists the records that failed | Lists the records that failed | Lists each skipped lead with the reason |
| Customer messages | Workflow emails still go out | Workflow emails still go out | Held back and listed |

MADIO follows both on owner transfer and on reporting failures instead of stopping, and goes further on customer
messages, because here a message is often a WhatsApp to the customer's phone.
