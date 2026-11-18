# Attendance

**Code:**
- `backend/attendance_rules.py` (the rules: pure functions);
- the "Attendance" blocks in `server.py`: check-in / check-out with geofence, plus shifts, leave, holidays, muster,
  board and route tracking;
- `api_hr.py` (leave requests, `/api/v1/leave`);
- `frontend/src/pages/Attendance.jsx` and `frontend/src/components/attendance/*`;
- `RouteTracker`, mounted in `App.js`.

**Tests:** `backend/tests/test_attendance_plus.py`, plus the earlier attendance and payroll tests.

## Tabs

| Tab | Who | What |
|---|---|---|
| My attendance | everyone | Check-in / check-out against the work location (GPS), selfie, the month at a glance, leave balances, history |
| Today | managers | Who is in, late, not in yet, out, missed check-out, on leave, holiday / weekly off; where they punched; route |
| Muster | managers | The month for everyone: one code per day, totals, payable days; **Excel** download |
| Leave | everyone | Apply (CL / SL / EL / LOP); managers approve or reject |
| Settings | admins | Working hours and rules, holidays, work locations, each person's timings / locations / route tracking |

A **manager** is an admin, an accountant, or someone whose Role has *approve* on Attendance.

## Rules (`attendance_rules.day_status`)

Company settings live in `settings` key `attendance`. The defaults:
- shift 10:00–19:00;
- 15 minutes' grace;
- a full day is 7.5 hours worked, a half day 4 hours;
- Sunday is the weekly off;
- CL 12 / SL 6 / EL 15 days a year;
- a reminder to check out 30 minutes after the shift.

A person can have their own shift and weekly off (`attendance_profiles`). Times are India time.
Days before a person's **counted from** date (`joined_on` on the profile, else the day their login was made,
`attendance_rules.counts_from`) are blank, not absent; set it in Settings → staff table for people who joined
before their login was made.

| Code | When |
|---|---|
| P | worked at least a full day (or an admin regularized the day) |
| L | as P, but checked in after shift start + grace |
| HD | worked at least a half day, less than a full day |
| A | no check-in on a working day, a short day (under a half day), or marked absent |
| MC | checked in, never checked out (a past day): counted as a half day, as payroll always has |
| LV | approved leave |
| H | a company holiday |
| WO | the person's weekly off |

The flags shown alongside the code:
- **early out**: checked out before shift end − grace;
- **overtime**: worked beyond the shift's length, when it's 30 minutes or more.

**Payable days:**
- P / L / H / WO count 1;
- HD / MC count ½;
- paid leave counts 1; LOP counts 0.

**Leave balances:** the year's quota minus approved days in that calendar year. Pending days are shown separately.

A leave request's `category` (CL / SL / EL / LOP) sets `leave_type`: LOP is Unpaid, the others Paid. So the existing
payroll import keeps working.

## Work locations (geofence)

- Admins add **work locations**: name, the place's coordinates ("Use where I am" or copied from Google Maps), and a
  radius. Each person is assigned the ones they work at.
- A check-in is judged against the **nearest** of the person's locations. Anyone without a location is judged against
  the office in Business Settings.
- A punch outside every location is recorded and flagged, never refused.
- The earlier `users.assigned_site_ids` still works when a person has no locations set here.

## Selfie

The check-in takes a photo with the phone's front camera (`capture="user"`). The browser shrinks it to 480 px before
sending.

The company can require one at check-in. Only a JPEG / PNG photo is accepted (≤ 600 KB).

As before:
- the photo is never returned in lists; only an admin can open it, per record (audited);
- it is purged with the raw GPS after 60 days (`POST /admin/attendance/cleanup`).

## Route tracking (opt-in, per person)

An admin switches it on per person: Settings → Staff → **Track**. Use it only for field staff who have been told.

While that person is checked in and the CRM is open on their phone, the page sends their location every few minutes
(default 5) to `POST /attendance/track`. They see a **"Route recording while you're checked in"** notice the whole
time.

The server keeps a point only when all of these hold:
- tracking is on for that person;
- they are checked in today;
- they have not checked out.

At most one point per half-interval is kept, and at most 1,500 a day.

Managers open a person's route from the Today board (`GET /attendance/track`). It shows:
- distance travelled;
- the places stayed at (10 minutes or more within 120 m);
- a sketch of the path, and a link that opens it in Google Maps.

Every opening is audited ("attendance_route_viewed"). Routes are deleted with the raw GPS after 60 days.

A web page can't record when the CRM is closed or the phone is locked. Continuous background tracking would need a
phone app.

## Other changes

- Attendance dates are India dates. They were UTC dates: a punch before 05:30 was filed under the day before.
- Times on the attendance screen show India time. They showed UTC clock time.
- A timed **Check out** reminder appears in the bell (and pops up) once the person's shift has ended and they are still
  checked in.

## Attendance and salary
Payroll (People → Payroll, `/v1/payroll/calculate`) reads each day of the pay period the way the muster does:
1. an HR correction from the kiosk panel (`hr_attendance_logs`) for that day, if there is one;
2. else the person's own check-in / check-out on the Attendance screen, judged against their shift (present, late,
   half day, missed check-out);
3. else approved leave: paid, except leave marked Unpaid or category **LOP**;
4. else a company holiday or their weekly off: paid;
5. else absent: loss of pay.
Days before the person started (their attendance start or account creation) are neither paid nor loss of pay.

A **monthly** salary is paid for the payable days out of the calendar days of the period (salary ÷ days × payable
days); a half day or a missed check-out pays half. A **daily wage** is paid for the days worked. Overtime comes from
the shift (worked beyond its length, at least 30 minutes) and is paid only to people marked overtime-eligible. Late
days and missed check-outs are listed as exceptions, which hold back approval until someone allowed overrides them.
The payslip shows how the days were counted (present, half day, paid leave, holiday, weekly off, loss of pay …).

Before this, payroll read only the kiosk corrections: check-ins made on the Attendance screen never reached salary,
and Sundays and holidays counted as loss of pay. (`api_hr._attendance_breakdown`; tests in
`tests/test_attendance_payroll_link.py`.)
