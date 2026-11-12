# Navigation: menu order by daily use, and the phone / tablet tab bar

**Source of truth:**
- `frontend/src/lib/nav.js`: pages, routes and grants.
- `frontend/src/lib/navModel.js`: `SECTIONS` (the order), `FOLDED_BY_DEFAULT`, `QUICK_IDS` (the tab bar).

**Tests:** `lib/navModel.test.js`, `lib/routeMap.test.js`, `components/modern/ModernSidebar.test.jsx`.

A section with nothing the person may open is not drawn. Hiding a link is not access control: every API route checks again.

**Folded into another screen, not deleted:** Follow-Up Alerts (`/alerts`) no longer has its own My Day entry —
too many separate "what do I do today" screens felt redundant with Daily Planner, which now carries the same
overdue/due-today items as a panel ("Due today & overdue", `GET /my-day` → `alerts`, own records only, same
rule as its `going_cold` panel) with a "See all →" link to the full page. The page itself, its route and its
permission grant are unchanged — `navModel.js`'s `HIDDEN_FROM_SIDEBAR` only removes the sidebar row.

**Day-planning is one section now, not five sidebar rows:** Daily Planner, Tasks, Meet Planner, Lead
Follow-ups and Work Scheduler are the same job — planning the day, for yourself or (Work Scheduler) for the
team — so only Daily Planner keeps a My Day row. The other four are reached from a shared tab strip
(`components/PlannerTabs.jsx`: Today / Tasks / Meetings / Follow-ups / Team, one tab per `canAccess` grant,
hidden entirely below two open tabs) that sits under the page header on all five screens, navigating between
their real routes — each page is otherwise completely unchanged (own route, own tests, own permission grant).
`navModel.js`'s `HIDDEN_FROM_SIDEBAR` removes their sidebar rows the same way it does Alerts'.

## Why this order (measured, Oct 2026)

The order follows the production request log (Render) for a week after go-live.

- **Sales logins** mostly loaded:
  - Home (follow-ups summary);
  - Leads;
  - the Store Walk stock search (`/inventory/lookup`, the heaviest single use);
  - Quotations;
  - Tasks and the Daily Planner.
- **The accounts login** mostly loaded Outstanding, Tax Invoices, Payments, Money Requests and Wallets & Cashbooks. It also tried Sales, Stock and Quotes screens it has no grant for.

So "My Day" comes first, then selling, orders and delivery, and the accounts desk. Weekly tools sit lower, and Reports, People & Admin and Setup start folded.

## Sections

| Section | Pages (most used first) |
|---|---|
| My Day | Dashboard, Daily Planner (→ Tasks, Meetings, Follow-ups, Team via its tab strip), Start here |
| Sales | Leads, Store Walk Quote, Deals / Quotes, Quote Follow-ups, Visitors, Call Log, Customers, Architects, Pipeline, Quote Builder |
| Orders & Delivery | Sales Register, Delivery Challans, Projects, Site Survey, Service & Warranty, Manufacturer Orders |
| Accounts | Accounts Desk, Outstanding, Tax Invoices, Payments & Tax Invoices, Money Requests, Wallets & Cashbooks, Profit & Loss, Project P&L, Incentives, Payroll, Petty Cash (history) |
| Catalogues & Studio | Catalogues, Virtual Catalogue, Architect Studio, Vendor Brochures |
| Stock & Purchasing | Stock, Stock Ledger, Purchase Orders, Inv. Analytics |
| Reports *(folded)* | Sales Tracker, Analytics, Reports, Executive Analytics, Record Chain |
| People & Admin *(folded)* | Attendance, Discussion Board, Role Manager, Audit Trail |
| Setup *(folded)* | Form Builder, Workflows, Flows, Data Centre, Go-live Data |

Folding and the collapsed sidebar are remembered per browser (`madio.nav.closed.v2`, `madio.nav.collapsed`). The section of the page you are on never folds.

What each role sees:
- **Accounts login:** My Day, then Accounts.
- **Sales login:** My Day, Sales, Catalogues & Studio, and Orders & Delivery where granted.

The Lightning shell (the default since 2026-11-12, `lib/apps.js`; `REACT_APP_UI_SHELL=modern` restores the sidebar) uses the same order for its tabs. Its launcher lists Finance second.

## Screen sizes (`components/modern/*`)

- **Laptop and desktop (≥ 1024px):** top bar plus the grouped sidebar, which can collapse to an icon rail. Quick add lead sits above the menu.
- **Phones and portrait tablets (< 1024px):**
  - the sidebar becomes a drawer (☰ or Menu), and pages get the full width;
  - a bottom tab bar (`MobileTabBar.jsx`) holds four pages plus **Menu**: the first four entries of `QUICK_IDS` the person can open;
  - sales see Home, Leads, Store walk, Quotes; accounts see Home, Outstanding, Invoices, Payments;
  - the bar steps aside on full-screen flows with their own bottom bar (Store Walk, Quote Builder, Virtual Catalogue);
  - pages leave room for it, and reminder pop-ups sit above it.
- **Touch screens (`pointer: coarse`):** menu rows and tab-bar buttons are at least 44px tall (`.touch-target` in `index.css`).

Pages whose data comes from another module also need that module in the person's Role (`PAGE_MODULES`,
`docs/ACCOUNTS_HOME.md`), so the menu never offers a page whose requests would be refused. The accounts login opens
on the Accounts Desk (`/`).

## Sub-pages and hubs (reached from their parent, highlighted under it)

- `/customers/:id`, `/projects/:id`, `/quotes/ws/:id`, `/quotes/builder/:id`, `/architect-studio/boards[/:id]`.
- `/approvals`, `/finance/tally`, the `/admin/*` hubs.
- `/login` and the public catalogue `/c/:token` are outside the menu on purpose.

## Checked

- Every sign-in-protected route in `App.js` resolves to a menu entry. A test reads `App.js`, so a new route without a parent fails.
- Every menu route is served, and no two entries share a route or label.
- Each page is in exactly one section, and nothing was removed. Store Walk Quote now has its own place under Sales; before, it was only appended at the end.
- Deep links keep the page and its section marked (`aria-current="page"`, `data-current-section`).
- Role visibility is the existing rule (`makeVisible`).

### One row for the planner in the Lightning shell (2026-11-12)
Tasks, Meet Planner and Work Scheduler used to be app tabs **and** tabs on Daily Planner's strip, so the People app showed
the same three pages in two rows. They are now only on the strip (`PLANNER_FOLDED` in `lib/apps.js`); Sales and Delivery
carry one *Daily Planner* tab in place of *Tasks* and *Meet Planner*. While you are on any of them the *Daily Planner* tab
stays lit (`activeTabId`), and Daily Planner opens in the People app unless you chose another app that has it
(`appForPage`). Lead Follow-ups is on the strip too and keeps its own Sales tab. Someone who can't open Daily Planner has
no strip, so they get the pages as tabs instead (`tabsFor`). Routes, permissions and the pages themselves are unchanged.
