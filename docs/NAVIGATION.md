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

### Sales in ten tabs (2026-11-12)
The Sales app had 19 tabs, 8 of them under "More", and several were views of the same thing. It is now ten, along the way
a sale goes, with nothing under "More":

| Tab | On the strip under its title |
|---|---|
| Dashboard | |
| Visitors | |
| Leads | Follow-ups (Lead Follow-ups), Call Log |
| Store Walk Quote | (its own tab: it is used on the showroom floor) |
| Deals / Quotes | Pipeline board, Follow-ups (Quote Follow-ups), Quote Builder |
| Sales Register | |
| Contacts | Customers, Architects |
| Catalogues | Virtual Catalogue, Architect Studio, Vendor Brochures (landing-price holders) |
| Daily Planner | Tasks, Meetings, Team |
| Start here | |

- The groups are `TAB_GROUPS` in `lib/apps.js`; the strip is `components/SectionTabs.jsx` (Daily Planner's stays
  `PlannerTabs.jsx`), mounted under the header of every page in a group. Lead Follow-ups moved from Daily Planner's strip
  to Leads': it is leads work, and Daily Planner already shows what is due and going cold.
- The tab stays lit on every page of its strip (`activeTabId`); a page with no tab in the chosen app opens in the app
  that has it (`appForPage`). Someone who can't open a group's first page gets its other pages as tabs (`tabsFor`).
- Nothing was deleted: every page keeps its address, permission grant, tests and screen. The strips are in the pages, so
  they also show in the modern (sidebar) shell, whose own rows are unchanged.


### Top or left menu, chosen by each person (2026-11-28)

Each person picks their own menu in the account menu (the round initials button, top right): **Menu: Top | Left**.

- **Top** (the default) is the Lightning shell: app launcher and the app's tabs along the top (`components/lightning/*`).
- **Left** is the modern shell: the grouped left-hand menu, with a drawer and the bottom tab bar on phones (`components/modern/*`).

The page changes at once, without a reload. The choice is saved on the person's account (`users.ui_prefs.menu_layout`,
`PUT /me/preferences`, sent back with `/auth/me` and `/bootstrap`), so it follows them to every device, and a copy is kept
in the browser (`localStorage` `madio.menuLayout`) so the page opens in the right layout straight away. An account with
no choice gets the build's default (`REACT_APP_UI_SHELL`: top unless it says `modern`). Both menus list the same pages
by the same access rules (`canAccess`, admin-only, landing-price-only), so switching never changes what anyone may open.
Code: `lib/menuLayout.js` (`useShell`, `setMenuLayout`), `components/MenuLayoutSwitch.jsx` (the switch and
`MenuLayoutSync`). A build set to `REACT_APP_UI_THEME=baseplate` or `REACT_APP_UI_SHELL=sidebar` keeps its one layout and
shows no switch.

### Seven apps, about 35 tabs, and a grouped Menu (2026-12-17)

The owner asked for a simpler, better-ordered menu that works on phones, tablets and laptops (plan: Claude Doc
"MADIO CRM revamp: menu, devices, workflows and four screens").

- `APPS` in `lib/apps.js` is now Sales, Delivery, Stock & Buying, Money, Team, Insights, Setup: 35 tabs instead of
  ~70, and each page appears as a tab in one app's row at most twice (Orders is in Sales and Delivery, Daily Planner in
  Sales and Team). App ids are unchanged, so each person's saved app choice still works.
- `TAB_GROUPS` gained strips for Stock (product sets, MAP materials, analytics), Purchase orders (vendor orders,
  procurement), Transfers (counts, ledger), Invoices (payments), Wallets (money requests, Tally, old petty cash),
  P&L (project P&L, incentives), Attendance (payroll), Service (feedback), Dashboards, Analytics (reports, executive,
  record chain, alerts), Workflows (flows), Data Centre (go-live, staff import, data check, recycle bin, audit trail,
  greetings), and Home (Start here). WhatsApp moved onto the Leads strip.
- Groups whose pages draw the strip themselves are listed in `PAGE_MOUNTED_GROUPS`; for every other group the Lightning
  shell draws `SectionTabs` above the page (`placement="shell"`), so a new group needs no page edits.
- The App Launcher ("Menu") lists every page the person can open, grouped under its app, strip pages included
  (`launcherSections`). On a phone the search box no longer grabs focus, so the keyboard doesn't cover the menu.
- Page search: the header search and the Menu search match page names and the words people use (`PAGE_KEYWORDS`:
  "e-way", "GRN", "wallet", "salary"…), via `matchPages`. Record results follow the page hits.
- Borrowed: Salesforce's App Launcher (apps, then every item, searchable) and Dynamics 365's site map (areas → groups →
  subareas), with Dynamics' grouping shown as a strip under the tab rather than a deep left tree, so phones keep the
  bottom bar and one row of tabs.

### Menu search and recent pages (2026-12-18)

Jags asked for "a search for Menu function for quick access". Finding a page no longer needs knowing which section it sits in:

- **Left menu:** a "Search menu" box under Quick add lead. Type two letters of a page's name, or a word people use for it
  (`PAGE_KEYWORDS` in `lib/apps.js`: "GRN", "salary", "e-way", "petty", "walk-in"…). While typing, the hits (with the
  section each one lives in) take the sections' place; ↑/↓ pick, Enter opens, Esc clears. Empty and focused, it lists the
  six pages you opened last. With the menu collapsed to icons, a search icon opens the same search as a box.
- **Any screen, either layout:** press `/` (not while typing in a field) for a "Go to a page" box
  (`components/nav/PageJumper.jsx`). The top-menu (Lightning) layout gets it too, beside its App Launcher search.
- **Top bar search (Ctrl/⌘ K) in the left-menu layout** now also lists matching pages above records, as the top-menu
  layout's did already.
- Only pages the person may open are ever offered: the search runs on the same sections the menu draws
  (`buildSections(makeVisible(...))`, or the launcher's sections), so cost-only and admin-only pages stay hidden.
- Recent pages are kept per browser (`madio.nav.recent`, ids only), and pages the person can no longer open drop out.

How the big CRMs do it: Salesforce's App Launcher has a "Search apps and items" box and the navigation bar keeps recent
items per object; Dynamics 365 model-driven apps have a site-map search ("Search pages") in the left pane plus Recent and
Pinned lists. MADIO now has both pieces: a menu search with recent pages, and a shortcut key to reach it from anywhere.

### Menus in order of use (2026-12-18)

Jags: "the menus are not ordered in the order of usage". Reordered from about an hour of live server traffic a day,
Dec 11-18 (no page added or removed, access unchanged):

- Top menu apps: Sales, Stock & Buying, Delivery, Money, Team, Insights, Setup.
- Sales tabs: Home, Quotations, Store walk, Visitors, Leads, Contacts, Sales orders, Daily Planner, Catalogues.
- Stock tabs: Stock, Purchase orders, Goods receipts, Transfers. Team tabs: Approvals before Daily Planner.
- Left menu sections: My Day, Sales, Stock & Purchasing, Orders & Delivery, Accounts, Catalogues & Studio, Reports,
  People & Admin, Setup; inside them Quotations, Store walk, Visitors and Leads lead Sales, Approvals comes second in
  My Day, and Purchase orders, Goods receipts and Transfers follow Stock.

Salesforce lets each person reorder an app's nav items ("Edit nav items"); Dynamics 365 orders the site map per app
by the admin. Here the order comes from measured use; each person's own Recent list (menu search) covers the rest.

### Phone fit on admin and money pages (2026-12-18)

22 pages (Cashbook, Payments, Attendance, Reports, Tally ledger, Project P&L, Incentives, Setup pages and others) used a
fixed 24 px page margin; on a phone they now use 16 px (24 px from 640 px up), as the newer pages already do. The sales
ageing tiles on Outstanding show two to a row on phones (four on laptops), and the size boxes on the stock item form
two to a row on phones.

## Everyday pages and More (Dec 2026)

Jags asked to make the menus easier because many pages are rarely used. Each menu section now lists the pages the team
uses every day; the rest sit one tap away under **More (n)** in that same section (left menu), under **+ n more** in the
App Launcher, and in the **More** list of the top tabs. The menu search ("/") still finds every page, and no access
changes: roles decide which pages someone may open, this only decides which of those are listed first.

- The everyday list is `EVERYDAY` in `frontend/src/lib/menuUse.js`.
- Each person's own habits count too: a page they open on 3 or more days in 30 joins their everyday list in that
  browser (kept in localStorage `madio.nav.use`; `recordVisit` notes each page they open).
- The page you are on is always listed. A section whose pages are all rarely used shows them all.
- Which sections have More opened is remembered per browser (`madio.nav.more`).

How others do it:
- **Salesforce Lightning:** the admin sets each app's navigation items per profile; each person can add or reorder
  their own with "Personalize your nav bar"; everything else lives in the App Launcher ("View All"). On the phone a
  few bottom tabs per profile, the rest under Menu.
- **Dynamics 365:** each app module's site map shows only the areas for that role, plus "Recent" and "Pinned" lists.
- **MADIO:** roles already trim the list (like Salesforce profiles / Dynamics security roles); instead of asking an admin
  to curate nav items, the menu learns each person's regular pages from use, and search covers the rest.

## Phone tabs per role (Dec 2026)

On phones and portrait tablets the bottom bar holds four tabs and Menu (everything else, with search).
- An admin can pick a Role's four tabs on **Roles & Permissions → Phone tabs** (`role.mobile_tabs`, cleaned to up to
  four page ids on the server). A tab the person can't open is skipped.
- Left blank, the tabs come from the set that fits what the person opens (`TAB_SETS` in `lib/navModel.js`):
  owners (admin) Home, Approvals, Quotes, Outstanding; sales Home, Leads, Store walk, Quotes; accounts Home,
  Outstanding, Invoices, Payments; stock Home, Stock, Goods in, Transfers; delivery Home, Orders, Challans, Service.

How others do it: Salesforce mobile lets the admin set the navigation items per profile, with "More"/Menu for the
rest; Dynamics 365 mobile follows the app's site map per security role. Here the admin's pick is optional because a
sensible set is chosen from the Role's access.

## Ask MADIO in the phone bottom bar (Dec 2026)

On phones and portrait tablets the bottom bar now reads: two role tabs, **Ask** (sparkle), the other two role tabs, Menu.
- The Ask tab opens the same full-screen Ask MADIO panel as the sparkle button in the top bar (`openAskMadio()` sends one
  window event that the top bar's AskMadio listens for), so there is one panel and one conversation, never two.
- The panel keeps its iPhone behaviour from #218: full screen above the tabs, sized to the part not covered by the keyboard.
- Screens with their own bottom action bar (store walk, quote builder, virtual catalogue) still hide the whole bar.

How others do it:
- **Salesforce mobile:** the Agentforce (Einstein) assistant is one tap away from every screen, opening as a full-screen
  chat; the bottom navigation keeps four items plus Menu.
- **Dynamics 365 Sales mobile:** Copilot opens as a full-height side pane from the app bar on any record or list.
- MADIO follows both: a fixed one-tap entry on phones and the same panel everywhere.
