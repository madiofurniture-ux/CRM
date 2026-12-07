# Guidance for the team

Made for people new to software: every screen says what to do next, in plain English.

## Start here (`/start`)

**Your first week**, for the kind of person you are (2026-11-12). The page opens with a guide chosen from what the
person can open (`guideRole` in `lib/guides.js`; Roles are the company's own, so their names don't decide it):

| Guide | Who | Picked when |
|---|---|---|
| Administrator | owner, administrators | `role = admin` |
| Accounts | accountant, finance executive | accountant login, or Invoices / Cashbook without leads or quotations |
| Manager | manager, team lead | leads or quotations **with the approve grant** |
| Sales | sales executive, associate | leads or quotations |
| Reception | receptionist | visitors or calls, no leads / quotations |
| Store and delivery | store keeper | inventory |
| Everyone else | anyone | none of the above |

Each guide is a few **stages** (Day 1, First week, When you are ready) of task cards, a short intro and its own "Good
habits". A card the person can't open is left out, so one guide fits Roles with more or fewer modules; setup cards
(Role Manager, Staff import, Data check, Flows, approvals) are for administrators only. **Guide for** lets anyone read
another guide (a manager coaching a new salesperson); the choice is remembered in that browser. Below the stages,
**Other things you can do** lists every other task the person can open. Progress ("3 of 9 learnt") counts the guide's own
cards.

**Find your way around** (open until the first card is learnt) explains the layout: the app launcher, the tabs, search,
the bell, the Help button, and Items to Approve.

The task cards (each with **Steps**, **Show me**, **Open**; learnt when its walkthrough is finished or it is opened here):
walk-in, **turn a walk-in into a lead**, new lead, Store Walk, quotation, **the customer said yes: make the order**, follow-ups, phone call, check in, plan my work, find a customer, share a
catalogue, record a payment, check a vendor's invoice, **approve or reject a request**, **send something for approval**,
**see and plan the team's day**, **see how the team is selling**, **Accounts Desk**, **money requests**, **receive goods**,
**count the stock**, **send goods to a customer**, and for administrators **Role Manager**, **Staff import**, **Data
check**, **set up an approval** and **automate a repeated job**.

**Who lands there:** sales logins open Start here once after signing in (unchanged: people who can open leads, quotes or
visitors and are not admin or accounts). **My dashboard** goes on to the usual home. Each person can untick *Open this
page when I sign in*. Everyone else finds Start here in the menu (My Day).

**Permissions:** it rides the grants people already have, so nobody needs re-permissioning. A task needs its page grant
(`perm`), plus where the page is open to everyone, the Role module it really needs (`grant`), plus `adminOnly` for setup.
It is not a new module id. No backend change: progress is the same `users.guide`.

### Brought up to date (2026-12-07)

The guide follows the December changes, in the words staff see on screen:
- Walk-ins: **Save & make lead** on the form, **Make lead** and the **Lead & quotations** column on the list
  (new card "Turn a walk-in into a lead" with a walkthrough; in the Sales and Reception guides).
- Leads: an open lead on the same number and division is shown, with **Save as a new enquiry** for a new requirement.
- Quotations: line kinds (stock with "N in stock · M to order", **Available option** for MAP / D&W), **Remove** a row
  with create or edit access, **Primary** quotation per lead and **Make primary**, lines locked once it is an order.
- New card "The customer said yes: make the order": **Convert to sale** (needs the convert access), Draft vendor POs made
  once per vendor, the ₹1,00,000 PO approval. Purchase Orders and Sales Register Help say the same. Goods-receipt cost,
  vendor invoice number and vendor payments have no screens yet, so the guide doesn't teach them.
- Search: phone numbers typed any way (+91, spaces, dashes); **Change to architect** on the customer page / Contact card;
  Help for Contacts and Architects.
- Access: **Works in every division (all teams)** on each person's user card.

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

Walkthroughs exist for walk-in, walk-in to lead, lead, store walk, quotation, follow-ups, call, check-in, task and approve. They point at the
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
it is a job people do often). To change who learns what, edit `PATHS` (task ids per stage) or `guideRole`.
Tests: `frontend/src/lib/guides.test.js` (every path names real tasks; the guide is chosen from grants; setup and money
tasks are gated).
