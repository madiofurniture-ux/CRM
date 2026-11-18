# Sales dashboard

Sales staff now open the app on **their own sales figures** (`/` for a sales login; also Insights → Sales Dashboard,
`/sales-dashboard`, and a link at the top of the company home screen). The company view stays at `/overview`.

**Tiles** (this month by default; also today / this week / quarter / financial year), each with the change against
the same days of the period before:
- **Walk-ins** they attended, and how many became leads.
- **New leads** assigned to them, and how many are open.
- **Quotations** they raised (value, count, won).
- **Follow-ups due**: late plus today (lead follow-up dates and quotations' next follow-up).
- **Sales booked** (orders they made) and **Collected** against them, with the balance still to collect.

Below: the follow-up list (late first, a call button on each), six months of sales and quotations, the funnel
walk-ins → leads → quotations → orders with conversion rates, open quotations by stage (value), open leads by stage,
sales by division.

**Whose figures**: "Mine" counts what the person owns (walk-ins: Attended by; leads: Assigned to; quotations and orders:
made by), "My team" their team's. An administrator, or a Role that sees all leads or quotations, can also choose
"Everyone" or one person. Nothing outside what the Role may open is ever counted.

Where: `backend/sales_dashboard.py` (`build`, `period_bounds`), `GET /dashboard/sales?period=&who=` in `server.py`,
`pages/SalesDashboard.jsx`; `App.js` `Home` sends sales logins there. Tests: `tests/test_sales_dashboard.py`,
`SalesDashboard.test.jsx`.
