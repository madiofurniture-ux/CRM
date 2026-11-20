# Activity timeline

One timeline on each lead, quotation and project, like the Activity panel on a Salesforce record page. It replaces
three separate pieces that each page used to wire by hand: the follow-up log (`LogTimeline`), the lead's remarks list
shown on its own, and the linked tasks panel (`LinkedTasksPanel`).

## What it shows

Newest first, with a filter per kind:

| Kind | Where it comes from |
|---|---|
| Note | the record's own `log` (`POST /log/{entity}/{id}`, as before) |
| Remark | a lead's `remarks_history` (still written from the lead form) |
| Stage change | the record's `stage_history` (written by the workflow on every stage move) |
| Call | `calls` for the same customer: the lead it was converted to (`lead_id`), the project (`project_id`), the customer (`customer_id`) or the same phone (last ten digits). A project leaves out calls filed against another project. |
| Task | `tasks` linked to the record (`ref` = its id; a project also its `project_id`). Done tasks are in the history; open ones sit apart under **Upcoming & overdue**, soonest first, overdue in red. |
| WhatsApp | messages in the WhatsApp conversations linked to the record (`lead_id` / `project_id`), its customer, or the same phone |

## Actions

- **Note**: the dated follow-up note, with type, confidence and (leads and quotations) the next follow-up date. Same
  request id on a retry, so a double click or a retry saves once.
- **Log a call**: type, outcome, minutes, call-back date (Callback only) and notes, saved through `POST /calls` with
  the record's phone, customer, project and division, so it also appears in the Call Log.
- **New task**: title, due date and time (a reminder 15 minutes before when a time is set) and priority, saved through
  `POST /tasks` with `ref` / `ref_type`, so it also appears in Tasks and Daily Planner. Ticking a task uses the Daily
  Planner toggle.

An action shows only when the person's Role allows it (calls create, tasks create, tasks edit to tick).

## Who sees what

`GET /activity/{entity}/{id}` (`entity` = lead / quote / project; `backend/activity.py` builds the list, the route is
next to `POST /log` in `server.py`):

- the record opens with its own rights and own / team / participant scope (`_timeline_record`, shared with
  `POST /log`): 403 without the right, 404 outside the scope or company;
- calls and tasks go through `_context_records`, so they need the calls / tasks grant, keep own / team scope and
  division limits, and tasks keep personal visibility;
- WhatsApp needs the Inbox grant (`whatsapp` view). A message's stored file address is never sent.

Screens: `components/ActivityTimeline.jsx` on the lead record page's Activity tab (`pages/LeadPage.jsx`), the project panel
(`pages/Projects.jsx`) and the quotation workspace's **Activity** tab (`pages/QuoteWorkspace.jsx`). The lead's Details tab and edit
form keep their Remarks box (`RemarksTimeline`): remarks are saved with the lead.

Tests: `backend/tests/test_activity_timeline.py`, `frontend/src/components/ActivityTimeline.test.jsx`.
