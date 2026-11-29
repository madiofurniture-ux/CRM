# Sales dashboards (pie charts)

For a team used to Salesforce dashboards: Insights → **Dashboards** (`/dashboards`, also a link on the Sales Dashboard)
shows Lightning-style dashboard components, one donut chart each, with the total in the middle and a legend that
writes out every slice (count, share, value).

| Object | Charts |
|---|---|
| Leads | by division · by person handling (Assigned to) · by status (stage) |
| Walk-ins | by division · by person handling (Attended by) · by status · by visitor type (footfall types, `visit_types.type_of`) |
| Quotations | by division · by person handling (Prepared by) · by status (stage) |

**Filters** (one bar, every chart follows it, remembered per browser): date (all time, today, this week / month /
quarter, financial year, custom range; by the record's `date`, else `created_at`), division (any of a walk-in's or
lead's divisions; "No division" for records without one), status (open / won or converted / lost, by the current stage),
person handling ("Everyone I can see", mine, my team, or one person for administrators and all-records Roles), and
**Count / Value ₹** (value = lead value or budget, quotation total with GST as the Quotations list shows it; walk-ins always count). A quotation is open / won / lost by its sales status (`lc.quote_status`), so a converted one counts as won.

**Click-through**: a wedge or legend row opens the records behind it in a side panel (newest first, up to 500), each
linking to its record page, as a Salesforce dashboard opens its source report. More than 9 slices fold the smallest into
a grey "Others" slice; clicking it lists all of them.

**Access**: only the modules the person's Role opens appear, and only the records it lets them see (own / team scope,
Role divisions, the company); "Everyone I can see" never widens that.

Where: `backend/dashboard_charts.py` (`build`, `records`), `GET /dashboard/charts` and `GET /dashboard/charts/records`
in `server.py` (Sales dashboard block, shares `_sales_owner_filter` with `/dashboard/sales`),
`frontend/src/pages/SalesDashboards.jsx` (nav id `sales-charts`, rides the leads / quotes / visitors grants).
Tests: `tests/test_dashboard_charts.py`, `SalesDashboards.test.jsx`.

## Home

Since 2026-11-29 Home (`/`) opens on these dashboards for everyone who can open leads, walk-ins or quotations
(admins included), as Lightning Home opens on a dashboard (`pages/HomeDashboards.jsx`). A strip under the header
(`components/home/DashboardTabs.jsx`) switches between **Dashboards** (the donut charts) and **Sales figures** (the
sales dashboard, `docs/SALES_DASHBOARD.md`), plus **Company overview** (`/overview`) for those with the Dashboard grant.
On Home the pick switches in place and is remembered per browser (`home.dashboard`); on `/dashboards` and
`/sales-dashboard` the same strip is plain links.

Who lands where (`App.js` `Home`):
- a launch page set for the person in Role Manager (`users.landing_page`) still wins;
- the accounts desk (money grants and no selling or no Dashboard grant) keeps the Accounts Desk;
- anyone else who can open leads, walk-ins or quotations gets the dashboards;
- the rest keep the company dashboard (`CommandCentre`).
Sales logins still see Start here once per sign-in while their guide's "show on sign-in" is on; "My dashboard" there
comes back to Home.
