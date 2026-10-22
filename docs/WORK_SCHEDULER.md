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

## API

- `GET /api/work-schedule?date=YYYY-MM-DD` → `{date, is_today, start_hour, end_hour, scope, people: [{id, name,
  attendance, tasks, meetings, overdue, stats}], stats}` (tasks view grant).
- `POST /api/work-schedule/tasks` `{title, assigned_to, date, time, priority, notes, remind_minutes}` (tasks create).
- `PATCH /api/work-schedule/tasks/{id}` any of `{assigned_to, date, time, done, priority, title}` (tasks edit). A task
  outside the viewer's board answers 404.

Tasks stay in the one `tasks` collection; the Tasks page, Daily Planner and reminders see the same records.

## Where things live

- Board logic (pure): `backend/work_schedule.py`; routes: "Work Scheduler" block in `backend/server.py`.
- Screen: `frontend/src/pages/WorkScheduler.jsx`; menu entry `work-schedule` in `lib/nav.js` (`perm: "tasks"`); Help
  text in `lib/guides.js`.
- Tests: `backend/tests/test_work_schedule.py`.
