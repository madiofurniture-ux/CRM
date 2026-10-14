# Navigation: route-to-menu mapping (sales-journey order)

Workflow-based recommendation, **not measured usage** (no usage analytics exist in the app). Source of truth: `frontend/src/lib/nav.js` (pages, routes, grants)
and `frontend/src/lib/navModel.js` (`SECTIONS`, the order). Tests: `lib/navModel.test.js`, `lib/routeMap.test.js`, `components/modern/ModernSidebar.test.jsx`.
Journey: lead captured → follow-up → customer → opportunity → quotation → order → project → delivery → after-sales; stock, finance, insight, people and setup support it
and sit lower. A section with nothing the person may open is not drawn. Hiding a link is not access control; every API route checks again.

| Section | Menu entry (route) | Grant | Notes |
|---|---|---|---|
| Dashboard | Dashboard `/`, Daily Planner `/daily-planner`, Follow-Up Alerts `/alerts`, Sales Tracker `/sales-tracker` | dashboard, daily-planner, alerts, analytics | |
| Lead Management | Leads `/leads`, Lead Follow-ups `/follow-ups`, Call Log `/calls`, Tasks `/tasks`, Visitors `/visitors` | leads (follow-ups ride leads), calls, tasks, visitors | **Quick add lead** button above the menu → `/leads?quick=1` (needs the Leads create right) |
| Customers | Customers `/customers` (+ `/customers/:id`), Architects `/architects`, Meet Planner `/meets` | customers, architects, meetplan | |
| Sales Opportunities | Pipeline `/pipeline` | pipeline | The existing deal board over quotes; no new module |
| Quotations | Deals / Quotes `/quotes` (+ `/quotes/ws/:id`), Quote Builder `/quotes/builder`, Quote Follow-ups `/quotes/followups`, Sales Register `/sales` | quotes, quote-builder, quote-followups, sales | Sales Register = confirmed orders |
| Architect Studio & Catalogue | Architect Studio `/architect-studio` (+ boards), Virtual Catalogue `/virtual-catalogue`, Catalogues `/catalogues`, Vendor Brochures `/vendor-brochures` | quotes / visitors / leads; vendor brochures landing-price holders only | Division categories live inside these pages (filters), not as separate links |
| Projects & Orders | Projects `/projects` (+ `/projects/:id`), D&W Survey `/dw-survey`, Manufacturer Orders `/manufacturer-orders` | projects, dwsurvey, manufacturer-orders | Manufacturer orders are fulfilment for a project: primary home here |
| After-Sales Service | Service & Warranty `/service` | projects | One page covers service tickets and warranty |
| Stock & Procurement | Stock `/inventory`, Stock Ledger `/stock-ledger`, Purchase Orders `/purchase-orders`, Inv. Analytics `/inventory/analytics` | inventory… | Purchase orders: primary home here (no duplicate under Projects) |
| Finance | Tax Invoices `/invoices`, Payments & Tax Invoices `/payments`, Outstanding `/outstanding`, Petty Cash `/petty-cash`, Money Requests `/money-requests` (+ `/approvals`), Wallets & Cashbooks `/cashbook` (+ `/finance/tally`), Profit & Loss `/finance/pnl`, Project P&L `/reports/project-pnl`, Incentives `/incentives`, Payroll `/people/payroll` | invoice-gen, finance-payments, outstanding, petty, expenses, cashbook, pnl, project-pnl, incentives, payroll | Payroll sits here per the brief; it keeps its own `payroll` grant |
| Insights & Reports | Analytics `/analytics`, Reports `/reports`, Executive Analytics `/executive`, Record Chain `/record-chain` | analytics, reports, executive, record-chain | Reports/Executive are behind the existing reversible module flag |
| People & Administration | Role Manager `/admin/roles` (+ `/admin/teams`, `/admin/roles-permissions`), Attendance `/attendance`, Team Board `/discussions`, Audit Trail `/audit` | roles (admin), attendance, discussions, audit-trail (admin) | |
| Setup | Form Builder `/admin/forms`, Workflows `/admin/workflows`, Flows `/admin/flows`, Data Centre `/data-centre` (+ `/admin/master-data`, `/admin/business`, `/admin/custom-fields`, `/admin/data-health`, `/admin/financial-year`), Go-live Data `/admin/go-live` | admin / data-centre | |

## Sub-pages and hubs (reached from their parent, highlighted under it)
`/customers/:id`, `/projects/:id`, `/quotes/ws/:id`, `/quotes/builder/:id`, `/architect-studio/boards[/:id]`, `/approvals`, `/finance/tally`, the `/admin/*` hubs above.
`/login` and the public catalogue `/c/:token` are outside the menu on purpose.

## Checked
* Every sign-in-protected route in `App.js` resolves to a menu entry (a test reads `App.js`, so a new route without a parent fails); every menu route is served; no two entries share a route or label.
* No duplicate entries: each page is in exactly one section. No placeholder pages. Nothing removed.
* Deep links keep the page and its section marked (`aria-current="page"`, section heading `data-current-section`); the current section never folds.
* Role visibility is the pre-existing rule (`makeVisible`); a salesperson with only sales grants gets Dashboard → … → After-Sales and no stock, finance, insight or setup headings (tested).

## Not built (nothing exists to link to) — roadmap
Lead Sources page (sources are a Master Data list), Complaints / separate Warranty records, Pending-approvals queue for quotes, Customer Receivables / ageing page, Supplier Bills,
Supplier Payments, Bank Accounts & Reconciliation, Tax/GST reports, Budgets page, Finance Settings, Finance Dashboard. See `docs/PHASE0_AUDIT.md`.

## Contextual links today vs wanted
Exists: customer page lists that customer's projects, quotes, payments and service (`/customers/:id`, `CustomerOverviewDrawer`); project page shows its context; follow-ups link to the lead.
Missing (next slice): lead → customer link in the lead drawer, quotation → project/customer links in the workspace header, invoice → payments / customer ledger.
Role-aware *reordering* is not implemented: order is fixed and predictable; relevance for each role comes from the permission filter.
