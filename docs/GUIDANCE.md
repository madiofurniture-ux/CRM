# Guidance for the team

Made for people new to software: every screen says what to do next, in plain English.

## Start here (`/start`)

Big cards for the jobs of a sales day, shown only when the person can open the screen they need:

1. A customer walked in
2. Add a new lead
3. Quote while walking the showroom
4. Make a quotation at the desk
5. Do today's follow-ups
6. Write down a phone call
7. Check in when you arrive
8. Plan my work
9. Find a customer
10. Share a catalogue
11. Record a customer payment
12. Check a vendor's invoice against the PO

Each card has:
- **Steps**: numbered, one action each;
- **Show me**: a walkthrough on the real screen;
- **Open**: goes to the screen.

A card is ticked "learnt" when its walkthrough is finished or it is opened from here. Below the cards are four good
habits (phone number first, a follow-up date on every lead, link the customer to every quotation, check in and out).

**Who lands there:** sales logins open Start here once after signing in. Sales logins are people who can open
leads, quotes or visitors and are not admin or accounts. **My dashboard** goes on to the usual home. Each person can
untick *Open this page when I sign in*. Everyone else finds Start here in the menu (My Day).

**Permissions:** it rides the grants people already have (any of dashboard, leads, quotes, visitors, tasks, calls,
customers, attendance and a few others), so nobody needs re-permissioning. It is not a new module id.

## Help on every screen

A **Help** button sits in every page header (all three shells). It opens a side panel with:
- what the screen is for;
- the steps for its main job;
- "Good to know" tips and common mistakes;
- **Show me on this screen**, and a link to all guides.

Screens without their own guide say so and point to Start here.

## Walkthroughs ("Show me")

The real screen is dimmed and one button at a time is lit up, with a card saying what to do (Back / Next / Close,
Esc closes):
- a step can open its screen first;
- a step can wait for the person to tap the lit-up button (e.g. "Log Visitor"), so the next step finds the form
  that opens;
- a button that isn't on the screen (no access, form closed) is said plainly, and the walkthrough carries on.

Walkthroughs exist for walk-in, lead, store walk, quotation, follow-ups, call, check-in and task. They point at the
screens' `data-testid` attributes, so renaming one means updating `lib/guides.js` (`guides.test.js` checks the
content is consistent).

## Tips on empty screens

Where a list is empty (Visitors, Leads, Quotations, Follow-ups, Customers, Call Log, Tasks), a short yellow line says
what to do first, with **Show me** where there is a walkthrough. `EmptyState` takes `tip` and `tour`. Each person can
switch tips off on Start here.

## Where things live

- Content (all wording, steps and walkthrough targets): `frontend/src/lib/guides.js`.
- Engine: `components/guide/GuideProvider.jsx` (`GuideProvider`, `HelpButton`, the walkthrough, `EmptyTip`,
  `isSalesPerson`).
- Page: `pages/StartHere.jsx`; route `/start` in `App.js`; the sales home redirect in `App.js` `Home`.
- Each person's progress: `GET` / `PUT /api/me/guide` (`users.guide`: `done`, `start_on_login`, `tips`; own record
  only).
- Tests: `frontend/src/lib/guides.test.js`, `backend/tests/test_guide.py`.

To add a guide for another screen, add an entry to `SCREENS` (and a task and walkthrough in `TASKS` / `TOURS` when
it is a job people do often).
