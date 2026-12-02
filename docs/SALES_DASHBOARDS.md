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

## Scorecard (interactive top of the page)

Added 2026-12-02 for the promoters and everyone who attends walk-ins. Above the donuts, the same filters drive:

- **Metric components** (Lightning metric tiles): Walk-ins (footfall, every type), Walk-ins made leads (with the rate
  over customer walk-ins: an architect on their own is footfall but never a lead), Leads created, Leads won,
  Quotations (count + value), Quotations won, each against the period before (as Sales figures: the previous period,
  or for a custom range the same number of days just before); Follow-ups overdue and due today (open leads by
  `follow_up_date`, open quotations by `next_follow_up`) are "as of today" and ignore the date filter.
- **Walk-in funnel**, one cohort: the period's customer walk-ins → became leads (`converted_lead_id`) → their lead got a
  quotation (any date) → a won quotation. Each step shows its rate of the step before.
- **Trend**: walk-ins, leads and quotations per day (≤ 31 days), week (≤ 6 months) or month (all time: last 12).
- **Scorecard by person**: walk-ins attended, made leads, conversion, leads, leads won, quotations, quoted ₹, won ₹,
  overdue follow-ups; headings sort.

**Every number clicks through** to its records in the side panel (`GET /dashboard/charts/metric?metric=` with the
filters, plus `person` for a scorecard cell and `day_from` / `day_to` for a trend bar). A walk-in row opens the lead it
became. **Filters from a click**: the drill panel for a division / visitor-type / person slice or a person's cell offers
"Show only …", which sets that dashboard filter (a person only where the Role may pick one); filters in force show as
removable chips.

**Visitor type filter**: narrows walk-ins to that type and, by lineage, leads to those made from them
(`visitors.converted_lead_id`, or the lead's `visitor_id`) and quotations to those on those leads (`quotes.lead_id`), so "Referred by architect" shows what
architect referrals turned into. The status filter applies to the donuts only.

Where: `backend/dashboard_scorecard.py` (`build`, `metric_records`, `narrow_by_visit_type`), `scorecard` in
`GET /dashboard/charts`, `GET /dashboard/charts/metric`; `frontend/src/components/dashboards/Scorecard.jsx`. Same
Role rules as the donuts: rows come from `_visible_rows`, `person` only narrows.

## Partner analytics (promoters)

Partners / promoters need an elevated, detailed view of the whole business. As in Salesforce (a permission set with
"View All Data" for reports, without edit rights), this is special access, not a Role:

- **Permission**: `view_company_analytics` ("Partner analytics", `permissions.SPECIAL_ACCESS`). Administrators have it
  automatically; anyone else gets it from a permission set (Users → the person → Permission sets). The accountant's fixed
  special access does not include it.
- **Starter permission set**: "Partner analytics" is made once per company at start-up (`seed_partner_analytics_set`, run
  key `partner-analytics-set-1`) with only this permission and no module rows. Deleting it keeps it deleted.
- **What it adds on `/dashboards`** (`_partner_analytics`, `_company_rows` in `server.py`): every figure reads the whole
  company (still tenant-scoped, never the Role's own / team / division limits); a "Partner view · whole company" badge;
  **Sales Booked** (value, collected, vs before) and **Balance Due** tiles; a **By division** table (walk-ins, leads,
  quotations, quoted ₹, sales ₹, collected ₹, balance due ₹, Total row; a cell opens its records, a division name filters
  the page); Sales ₹ and Collected ₹ columns in the person scorecard. Visitor type lineage carries on to sales
  (`sales.lead_id` / `quote_id`).
- **Read-only**: it opens no list, record or edit right. Drill lists show the rows; opening a record still follows the
  person's Role.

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
