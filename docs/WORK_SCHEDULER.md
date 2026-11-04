# Work Scheduler

One day, everyone's work laid out by the hour: who is doing what, and when. Menu: My Day → **Work Scheduler**
(`/work-schedule`).

## Who sees what

| Viewer | Sees |
|---|---|
| Admin | Every active staff member of the company, plus a **Not assigned** row |
| Role with Tasks scope **All records** | Everyone, plus **Not assigned** |
| Role with Tasks scope **Team** | Their team (Team & Access) and themselves |
| Anyone else (own scope, or no Role) | Only their own day |

Shared division logins (MF, MAP, …) are not people and get no row; tasks given to them show under **Not assigned**.
An account without a Role sees only its own day even while `ALLOW_ROLELESS_ACCOUNTS` is on: tasks are personal unless a
Role says otherwise. The page rides the existing **Tasks** grant, so nobody needs re-permissioning. Everything is
scoped to the signed-in person's company.

## The board

- **By hour** (wide screens): one row per person; columns *Any time*, then one per hour (9 am–8 pm, wider when
  something is planned earlier or later). The current hour is highlighted on today.
- **By person** (phones open this): one card per person, their meetings and tasks in time order.
- **Week**: one row per person, one column per day (Monday to Sunday), each cell that day's meetings and tasks
  in time order, shaded when the person is on approved leave. Each day's header shows done/total. The arrows move a
  week at a time. Drag a task to another day and/or person; it keeps its time. **+** in a cell adds a task for
  that person on that day.
- **Goods in & out** (day and week): goods receipts and delivery challans for the day, with who handles them and
  their step; late ones come onto today (docs/STOCK_FLOW.md).
- Each row shows done/total, meetings, and how many tasks are still open from earlier days. On today, a badge says
  whether the person has checked **In**, **Left**, or is **On leave** (approved leave).
- Top figures: tasks, done (%), still open, from earlier days, meetings, and people with nothing planned.
- Meetings come from Meet Planner (created by the person or with them as an attendee); they are shown, not moved, here.

What counts as a task on a day: its planned `date`, or its `due_date` when it has no planned date (tasks made on the
Tasks page). Its time is `time_slot`, else `due_time` when due that day (`work_schedule.time_of`).

## Changing the plan

- **Drag** a task to another person and/or hour (*Any time* clears the time).
- **Tap** a task: change what, who, day, time, priority, or tick it done.
- **Tap the +** in an empty hour (or *Add task* at the top): give someone a task at that time. With a time, it pops up
  for them 15 minutes before (untick to switch that off).
- **Still open from earlier days**: unfinished tasks planned before today. Drag one onto the board or tap
  *Plan for today*.
- The tick box on a card marks it done / not done.

A task can only be given to someone on the viewer's board. Tasks that were carried forward by the Daily Planner's
rollover (`Rolled Over`) stay as history and can't be changed here. When a task with a reminder time moves, its
`due_time` moves with it, so the pop-up follows.

## My day (Daily Planner)

`/daily-planner` is the signed-in person's own day (`GET /api/my-day?date=`), whatever their scope:

- **Their tasks by the hour:** lead follow-ups are tasks too, plus *Any time*. Tap an hour to add a task at that time,
  with a 15-minute reminder.
- **Meetings.**
- **Quotation follow-ups due:** on today, overdue ones too.
- **Goods to receive and deliveries to make.**
- **Still open from earlier days**, with *Plan for today*.
- **Your deals going cold:** their own open leads and quotations with no meaningful activity for the company's first
  step (3+ days by default) and nothing booked, each with its suggested next step and **Follow up tomorrow** (the
  lead's date / the quotation's next follow-up: it then shows on tomorrow's day). See docs/FOLLOWUPS.md, "Going cold".

The tick box marks a task done; tapping a task moves it to another time or day.

*Bring yesterday's unfinished* (`POST /api/daily-planner/rollover`) carries only the signed-in person's own tasks:

- **Which tasks:** those assigned to them, planned for yesterday, Pending or In Progress and not ticked done.
- **Never moved:** other people's tasks, tasks the person created for someone else, or another company's.
- **What changes:** each original stays on yesterday as history, marked *Rolled Over*; a Pending copy is made for
  today with the same details.
- **Pressing again** copies nothing more.
- **Other people's work** is moved on the Work Scheduler (*Plan for today*, drag), whatever the viewer's role.

## Tasks and Meet Planner are merging (step 1 of 2)

Tasks and Meet Planner did the same job — plan something for a time, with who it's with — under two different
collections with two different screens. Step 1: a Task can now hold `end_time`, `location` and `attendees`, so a
timed appointment (what used to need Meet Planner) is just a Task whose `due_time` is its start and `end_time` its
end; it shows with its time range, a location pin, and its own **Add to Google Calendar** link, same as a meeting
used to. New ones get category "Meeting" (Master Data → Lists → Task categories).

Meet Planner stays fully working for now — nothing is forced. An admin can move every existing meeting into Tasks
from the Meet Planner page ("Move all meetings into Tasks"): each becomes a task (`category: "Meeting"`,
`merged_from_meet_id` pointing back at the original), the originals are archived (not deleted) in
`meets_merge_archive`, and Meet Planner is left empty. "Undo last merge" puts the last batch straight back and
removes the tasks made from them — safe to use right after a merge; anything done to those tasks since (edited,
completed) is lost, same as any other undo. Both are admin-only (`require_admin`), tenant-scoped, and idempotent
(merging twice with nothing left in Meet Planner does nothing the second time).

- `GET /api/meets/merge-into-tasks/preview` → `{count, sample}` — read-only, for the confirm dialog.
- `POST /api/meets/merge-into-tasks` → `{merged}`.
- `POST /api/meets/merge-into-tasks/undo` → `{restored}`; 400 if nothing is archived.

Step 2 (separate, later): once this has been live a while, retire the Meet Planner page, route, `meetplan`
permission and the `meets` collection outright.

## API

- `GET /api/work-schedule?date=YYYY-MM-DD` → `{date, is_today, start_hour, end_hour, scope, people: [{id, name,
  attendance, tasks, meetings, overdue, stats}], stock, stats}` (tasks view grant).
- `GET /api/work-schedule/week?start=YYYY-MM-DD` → the Monday–Sunday week holding that day: `{start, end, days,
  today, scope, people: [{id, name, days: {date: {tasks, meetings, leave}}, stats}], stock: {date: [...]},
  per_day, stats}`.
- `GET /api/my-day?date=` → `{date, is_today, start_hour, end_hour, me, stock, quote_followups, stats}`.
- `POST /api/work-schedule/tasks` `{title, assigned_to, date, time, priority, notes, remind_minutes}` (tasks create).
- `PATCH /api/work-schedule/tasks/{id}` any of `{assigned_to, date, time, done, priority, title}` (tasks edit). A task
  outside the viewer's board answers 404.

Tasks stay in the one `tasks` collection; the Tasks page, Daily Planner and reminders see the same records.

## Where things live

- Board logic (pure): `backend/work_schedule.py`; routes: "Work Scheduler" block in `backend/server.py`.
- Screen: `frontend/src/pages/WorkScheduler.jsx`; menu entry `work-schedule` in `lib/nav.js` (`perm: "tasks"`); Help
  text in `lib/guides.js`.
- Tests: `backend/tests/test_work_schedule.py`; the merge: `backend/tests/test_meets_merge.py`; Task end_time
  validation: `backend/tests/test_task_times.py`.
