# Promoters' weekly meeting

One shared screen for the promoters' weekly connect: the minutes, the topics, what was decided and who does what by
when. Every promoter at the meeting agrees to the minutes from their own login, on the spot.

Page: `/promoter-meetings` (`frontend/src/pages/PromoterMeetings.jsx`, People app and the People & Admin section).
Rules: `backend/promoter_meetings.py`. Routes: `/promoter-meetings*` in `backend/server.py`. Collection
`promoter_meetings` (tenant scoped, in `tenancy.TENANT_COLLECTIONS`).

## Who sees it

Promoters only: administrators, and anyone with the special access "Partner analytics" (`view_company_analytics`).
The server checks this on every call (`_require_promoter`, 403 otherwise); the menu item and the route use the same
rule (`AuthContext.canAccess("promoter-meetings")`). Shared logins (`shared_login`) can open it but are never counted
as a promoter who has to agree. The page is not on the Role grid, because it is not a Role grant.

## How a meeting runs

1. Someone presses **New meeting**. Every promoter is added as present; the title defaults to
   "Promoters' weekly meeting, 15 Dec 2026".
2. During the meeting anyone adds and edits points under **Minutes**, **Topics** (Agreed / Still open / Parked, with what came of each),
   **Decisions** and **Action items** (each with an owner, who must be a promoter, and an optional due date).
   Someone who isn't there can be marked away; they are then not waited on.
3. Each promoter present presses **I agree to these minutes**. The agreement is to the version on their screen.
   Any change after that (an edit, a new point, a different owner, marking someone away) bumps the version and clears
   every agreement, so everyone always agrees to the same words. The screen says so when it happens.
4. When everyone present has agreed, the minutes lock and each action item becomes a task for its owner (category
   Meeting, `ref_type` `promoter_meeting`, `ref` the meeting id), so it shows in their Tasks, Daily Planner and
   reminders.
5. To change locked minutes, a promoter reopens them with a reason. The agreements are cleared; when they are agreed
   again the same tasks are updated (no duplicates; a task already done is left alone).

The next meeting shows the open action items from earlier agreed meetings, so the group starts with what's pending.
The owner of an action (or an administrator) can mark it done right on this screen, because a promoter with only
Partner analytics may not have the Tasks screen.
A draft can be deleted only while nobody has agreed to it (it stays in the database, marked deleted). Every change is kept in
the meeting's history (last 200), and starting, locking, reopening and deleting a meeting are in the Audit Trail.

All four see the same screen because each one reads the meeting again every 4 seconds while the page is open
(paused when the tab is hidden). Each change is one small server update on that point alone, so two people typing at
once don't overwrite each other's points; the attendance list is only written over the version it was read from.

## API

| Call | What it does |
| --- | --- |
| `GET /promoter-meetings/people` | The promoters (id, name) |
| `GET /promoter-meetings` | Meetings, newest first, with agreed / needed counts |
| `POST /promoter-meetings` | New meeting (`title`, `date`, `start_time`, `location`, all optional) |
| `GET /promoter-meetings/{id}` | The meeting, with `waiting_on`, `needed`, `me`, task status per action, earlier open actions |
| `PATCH /promoter-meetings/{id}` | Title, date, time, place, who is present |
| `POST /promoter-meetings/{id}/items` | Add a point (`kind` note / topic / decision / action) |
| `PATCH` / `DELETE /promoter-meetings/{id}/items/{item_id}` | Change or remove a point |
| `POST /promoter-meetings/{id}/agree` | Agree to `{version}`; 409 if the minutes changed since |
| `POST /promoter-meetings/{id}/withdraw` | Take back my agreement |
| `POST /promoter-meetings/{id}/reopen` | Unlock agreed minutes, `{reason}` required |
| `POST /promoter-meetings/{id}/items/{item_id}/done` | Owner or admin marks an agreed action's task done (`{done}`) |
| `DELETE /promoter-meetings/{id}` | Delete a draft nobody has agreed to |

## How Salesforce and Dynamics do it

- **Salesforce:** meeting notes live as Notes on an Event, follow-ups are Tasks linked to the record (WhatId), and
  sign-off is an Approval Process that locks the record; a change means recalling, editing and resubmitting.
- **Dynamics 365:** an Appointment activity with notes on its timeline, Teams meeting notes that create follow-up
  tasks, and Power Automate approvals that can require "Everyone must approve".

What we took: action items as real tasks for their owners, unanimous "everyone must approve", any edit resets the
approvals, and approved minutes are locked until someone reopens them with a reason. What we left out: a separate
approval setup screen, because the four promoters are the approvers every week.
