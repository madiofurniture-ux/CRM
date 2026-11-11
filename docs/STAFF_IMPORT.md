# Staff import (Admin → Staff import)

Reads MADIO's **Employee Data** sheet, shows what each person turns into, and on **Save** puts their details on
their account, gives them the Role for their designation (making the Role if the company has none) and makes a
login for anyone who has none. `backend/staff_import.py` (rules, no database), the "Staff import" block in
`server.py` (routes), `frontend/src/pages/StaffImport.jsx`. Admin only (`require_admin`); page id `staff-import`.
Tests: `backend/tests/test_staff_import.py` (a made-up workbook in the real sheet's layout, no real staff data).

## The sheet

Two lists on one page: the main table (SL.NO, Name, Designation, DOB, Documents Submitted, Date Of Joining, Blood
Group) and, below it, Name / Designation / **Id Numbers** (MF2412007 = MF, year 24, month 12, running number),
ending with a "HELPERS PAST DATA" block. The two lists are joined by name **and** designation **and**, where both
are known, the month in the ID against the joining month. That is what tells two people called Lakshmi apart. If it
cannot be done with confidence (no agreeing ID, or several), no ID is attached and the row says why.

* **Helpers are never imported**, current or past: they are not read into the result, only counted.
* Dates the sheet does not have stay blank. A joining date is never worked out from an ID.
* People who are only in the ID list come through with their ID and designation.
* A blood group is tidied (`B Postive` → `B+`); a date or group that can't be read is left blank with a warning.
* **Add a person by hand** on the screen for someone not on the sheet (name, designation, joined).

## Accounts

A person is matched to a staff account (never a shared role login, never an inactive one) by the employee ID saved
by an earlier import, then by the same name (any order, any capitals), and only as a *possible match* when one
account's name is part of theirs. Several candidates, or one account wanted by two people, is left out; the admin
can pick the account by hand. Nothing is saved for a possible match until it is ticked.

## What Save does (per row)

* **Save details**: sets `users.employee` = `{employee_id, designation, birth_date, joining_date, blood_group,
  documents}`. Kept on the account, outside the user models, so an ordinary user-form save never changes it. Only
  non-empty values are written; nothing is blanked. An employee ID already held by another account is refused.
* **Give Role / Change Role**: sets `role_id`. Ticked by default only when the person has no Role or already has the
  right one; **changing someone's current Role must be ticked**. An administrator's Role is never touched.
* **Make a login** (no account): username `first.last` (a number is added if taken), the Role, `role: user`, and a
  random 12-letter-and-digit **temporary password** that must be changed at first sign-in. It is shown **once** in
  the answer (`Cache-Control: no-store`) and is never stored in plain text, logged, or put in the audit trail.
  Not ticked by default for a Watchman (nothing for them to open).
* The whole list is re-checked on the server; one bad row stops the save before anything is written. A second Save
  of the same list changes nothing (matched by employee ID; no second account). Saves take turns per company.
* Every change is on the activity trail (`user` / `staff_import`, with before and after), and the audit log.

## Roles per designation

A Role with the designation's name is used if the company has one (its permissions are **never rewritten**);
otherwise it is made (`ROLE_FOR` in `staff_import.py`):

| Designation | New Role starts as |
|---|---|
| Manager | copy of Sales Manager (team scope, approve) |
| Sales Executive | copy of Salesperson |
| Finance Executive, Accountant | copy of Accounts |
| Receptionist | visitors (view/create/edit, all), calls and tasks (own), leads (view, own) |
| Associate | leads, visitors, calls, tasks (own), customers (view, own) |
| Watchman | none (a Role by name) |

These are starting points: change them in Roles & Permissions. Any other designation has no Role and no login is
made for it.

## Not covered

Attendance, payroll and leave balances do not read these fields yet; staff birthdays are not on the dashboard
calendar; the sheet's "documents submitted" is stored as text, not as files.
