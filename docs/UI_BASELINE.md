# UI baseline: one CRM on phones, tablets and computers (2026-12-11)

The CRM follows Salesforce Lightning (and the same patterns Dynamics 365 uses): a global header, an app bar with
the app's tabs and an App Launcher, a page header card with the object's icon tile, list views, and record pages
with highlights, a path and related lists. This page sets how that layout behaves on each kind of device. Every
new screen follows it; nothing here changes what a person may open (access stays on the server, docs/ROLE_ACCESS.md).

## Devices

| Device | Width | What it looks like |
|---|---|---|
| Phone (Android, iPhone) | under 640px | Lists as cards. Bottom menu with the person's four most-used pages and Menu (the App Launcher, full screen). Page actions on one line that scrolls; "New" floats at thumb height above the bottom menu. Pop-up forms open as bottom sheets. Record actions on one scrolling line. |
| Tablet (iPad, Android tablet) | 640 to 1023px | The computer layout with the bottom menu. Tables stay tables; a phone number never breaks over lines and the name column keeps room for a name. |
| Computer (Windows, Mac) | 1024px and up | Full app bar with every tab that fits, "More" for the rest, dense tables, Ctrl K (Windows) or ⌘ K (Mac) for search. |

Controls are sized by the **pointer, not the width**: on any touch screen (`pointer: coarse`) buttons, tabs and row
icons are at least 40 to 44px and form fields use 16px text so iPhones never zoom in when typing. A touch laptop
gets touch-sized controls; an iPad with a trackpad keeps compact ones.

Phones with a notch or home bar: the header, bottom menu, floating "New" and bottom sheets stay clear of them
(`viewport-fit=cover` plus `env(safe-area-inset-*)`).

## Building a screen

* **Header:** `Topbar` (title, subtitle, `actions`, `onAdd`). Do not build a page header by hand; the phone layout
  (scrolling actions, floating "New") comes with it.
* **Lists:** a plain `<table>` with a `<thead>`. On a phone `lib/responsiveTables.js` turns each row into a card:
  the column headed Name / Customer / Lead / Project / Vendor ... is the card's title (else the first column),
  every other column shows as "Label  value", and a column of only buttons becomes the card's action row.
  Give icon-only header cells an `aria-label` if the column needs a label. Add `data-no-stack` to a table that
  must stay a grid (line-item editors, print layouts, matrices). Tables with fewer than three columns are left alone.
* **Record pages:** `components/record/RecordPage.jsx` (highlights, path, tabs, related lists). Put actions in its
  `actions` prop.
* **Pop-up forms:** the usual `fixed inset-0 flex items-center justify-center` overlay with one panel inside becomes a
  bottom sheet on a phone by itself. Keep the panel as the overlay's first child.
* **Tab strips:** `SectionTabs`, `.rec-tabs` or `role="tablist"` scroll sideways on a small screen; never wrap tabs.
* **Dates:** always `fmtDate` / `fmtDateTime` from `lib/format.js` (11 Dec 26), never a raw `2026-12-11`.
* **Numbers:** list cells use tabular figures, so amounts line up.

## Entry forms: Visitors as the pattern

`pages/Visitors.jsx` (Log Visitor) is the model for a quick shop-floor entry form:

1. **One tap first:** what kind of record it is (here "Who came in"), as compact chips.
2. **The key that finds an existing record:** the mobile number, full width. A known number offers "Use this
   customer"; the name search opens only on request ("Find them by name").
3. **Only what's needed now:** name, area, interest, what they need, who attended (filled with the person logging it).
4. **"More details" folded away** (a `<details>`): fields that rarely change on the floor or follow from the choices
   above (Source, Remarks). Its summary line shows their current values. It opens by itself when editing.
5. **Footer:** the main save action plus at most one other. On a phone, Cancel is hidden (the X closes the form) so both
   buttons fit on one line.

New Lead (`pages/Leads.jsx`) follows the same pattern (Dec 2026 tidy-up): the phone first with "Use this customer" and
"Find them by name" (no separate search box or name-match popup); the architect asked once (with Source Architect the
Reference folds to "the architect above" unless someone else referred them); one staff box up front, Owner, with
Attended by under "More details" and saved as the owner's name when left blank; WhatsApp, email, address, map link,
date, stage, confidence and next action under "More details". On Log Visitor, Stage is not asked (the list's pill moves
it; once there is a lead its stage counts and the list says "On the lead"), Male / Female is not asked (a "This is a
company" switch only; older values are kept), and the list has no Value column (the form never asked for one).

In the list, the phone number sits under the name as a tap-to-call link rather than in a column of its own, and views
use plain words ("No lead yet", "Lead made") while keeping their stored keys.

## Checking a change

Run the in-memory server (`backend/tests/run_local_server.py`) with a production build of the front end and look at
390 x 844 (phone), 820 x 1180 (tablet) and 1366 x 768 (laptop). The page must not scroll sideways at any of them.
Emulated sizes check layout, not gestures; try a real phone for swipes and the keyboard.

## Files

`frontend/src/index.css` ("Device baseline" section), `frontend/src/lib/responsiveTables.js` (+ test),
`components/Layout.jsx` (watches the page's tables), `components/lightning/LightningShell.jsx` (bottom menu, full-screen
launcher on a phone), `components/modern/MobileTabBar.jsx` (shared with the left-menu layout), `components/Topbar.jsx`,
`components/record/RecordPage.jsx`, `public/index.html` (viewport).
