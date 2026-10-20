# People: special dates, photos and links (customers and architects)

Promoter notes items 10–12 (2026-10-18). `backend/people.py` (rules), "People" block in `server.py` (routes),
`frontend/src/components/PersonProfilePanel.jsx`, `SpecialDatesWidget.jsx`, `lib/specialDates.js`.

| What | Where it is kept | Route |
|---|---|---|
| Birthday, anniversary, up to 20 labelled special dates | on the customer / architect record (`birth_date`, `anniversary`, `special_dates`), **not** in the Customer / Architect models, so a normal form save (even a stale one) never changes them | `GET /people/{kind}/{id}/profile`, `PUT /people/{kind}/{id}/dates` |
| Profile photo | `profile_photos` (one small data URL per person; shrunk to 320 px JPEG in the browser, 200 KB limit). Works without file storage and never rides along in list responses | `GET / PUT / DELETE /people/{kind}/{id}/photo` |
| Links between people (Family, Spouse, Parent, Child, Sibling, Partner firm, Colleague, Referred by, Other) | `people_links` (one row per pair, shown on both sides; no self-links, no duplicates) | `POST /people/{kind}/{id}/links`, `DELETE /people/links/{link_id}` |
| Dashboard calendar | read from the records above; 29 Feb falls on 28 Feb in other years | `GET /people/upcoming-dates?start=YYYY-MM-DD&days=N` |

`kind` is `customer` or `architect`. Everything rides the record's own module (Customers / Architects): view to read,
edit to change; tenant-scoped (`profile_photos`, `people_links` are in `TENANT_COLLECTIONS`). A link to someone in a
module the Role can't open is left out of the profile; the calendar lists only the modules the Role can open.

Screens: the customer page (panel under the header), Architects → edit a contact (panel above attachments), and the
dashboard card "Birthdays & anniversaries" (month calendar with dots, list with "turns 41" / "12 years", WhatsApp
wishes link). Tests: `backend/tests/test_people.py`, `frontend/src/lib/specialDates.test.js`.

# Team status (presence)

Promoter notes items 5–6 (2026-10-18). `backend/presence.py` (rules), "Presence" block in `server.py`,
`frontend/src/lib/presence.jsx` (one shared feed), `components/team/TeamPanel.jsx`, dots in `pages/Discussions.jsx`.

* Every open CRM tab sends `POST /presence/heartbeat` about once a minute (not while the tab is hidden) and refreshes
  `GET /presence`. Kept in `presence` (tenant-scoped, one row per person).
* Status: **offline** if the last heartbeat is older than 3 minutes; otherwise a status the person chose
  (`PUT /presence/me`: In showroom, In a meeting, On site, Away; "Online (automatic)" clears it), else **In a meeting**
  when a Meet Planner entry of theirs (created by them or listing them as attendee) is on right now, else **Online**.
  Green = online, orange = meeting / showroom / site, yellow = away, grey = offline ("seen 5 min ago").
* Listed: active people of the same company with their own login; seeded shared role logins have no status.
* Header **Team** button (badge = colleagues around) opens a side panel: my status, everyone's status, and a quick
  1:1 chat over the same direct messages as Discussions (needs the Discussions grant). Discussions shows the same
  dots on the Direct Messages list, the open conversation and a Team list under Channels.
* Tests: `backend/tests/test_presence.py`, `frontend/src/lib/presence.test.js`.
